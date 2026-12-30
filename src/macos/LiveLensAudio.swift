// LiveLens macOS system-audio bridge.
//
// Captures system playback with a private Core Audio process tap and excludes
// this process, including its speech synthesizer. Audio is written to stdout
// as a JSON header line followed by interleaved little-endian Float32 PCM at
// the tap's native sample rate and channel count. UTF-8 text lines on stdin are
// spoken with AVSpeechSynthesizer; when the process is not enabled, stdin is
// still drained so Python can use one pipe protocol in both modes.

import AVFoundation
import AudioToolbox
import CoreAudio
import Darwin
import Foundation

func logError(_ message: String) {
    let data = (message + "\n").data(using: .utf8)!
    data.withUnsafeBytes { raw in
        _ = Darwin.write(STDERR_FILENO, raw.baseAddress, raw.count)
    }
}

func fourcc(_ value: String) -> UInt32 {
    value.unicodeScalars.reduce(UInt32(0)) { ($0 << 8) | UInt32($1.value) }
}

func bcp47(_ code: String) -> String {
    switch code {
    case "zh": return "zh-CN"
    case "zh-TW": return "zh-TW"
    case "en": return "en-US"
    case "ja": return "ja-JP"
    case "ko": return "ko-KR"
    case "fr": return "fr-FR"
    case "es": return "es-ES"
    case "de": return "de-DE"
    case "it": return "it-IT"
    case "pt": return "pt-PT"
    case "ru": return "ru-RU"
    case "ar": return "ar-SA"
    case "hi": return "hi-IN"
    case "th": return "th-TH"
    case "vi": return "vi-VN"
    case "id": return "id-ID"
    case "ms": return "ms-MY"
    case "nl": return "nl-NL"
    case "pl": return "pl-PL"
    case "tr": return "tr-TR"
    case "uk": return "uk-UA"
    case "el": return "el-GR"
    case "he": return "he-IL"
    case "fa": return "fa-IR"
    case "bn": return "bn-IN"
    case "sv": return "sv-SE"
    case "da": return "da-DK"
    case "cs": return "cs-CZ"
    case "ro": return "ro-RO"
    case "fi": return "fi-FI"
    default: return code
    }
}

func writeAll(_ fd: Int32, _ pointer: UnsafeRawPointer, _ count: Int) -> Bool {
    var offset = 0
    while offset < count {
        let written = Darwin.write(fd, pointer.advanced(by: offset), count - offset)
        if written > 0 {
            offset += written
            continue
        }
        if written < 0 && errno == EINTR { continue }
        return false
    }
    return true
}

func writeText(_ fd: Int32, _ text: String) -> Bool {
    let data = Data(text.utf8)
    return data.withUnsafeBytes { raw in
        writeAll(fd, raw.baseAddress!, raw.count)
    }
}

func jsonLine(_ object: [String: Any]) -> String? {
    guard JSONSerialization.isValidJSONObject(object),
          let data = try? JSONSerialization.data(withJSONObject: object, options: [.sortedKeys]),
          let text = String(data: data, encoding: .utf8) else { return nil }
    return text + "\n"
}

final class SpeechOutput: NSObject, AVSpeechSynthesizerDelegate {
    private let synthesizer = AVSpeechSynthesizer()
    private let voice: AVSpeechSynthesisVoice?

    var voiceName: String? { voice?.name }

    init(language: String) {
        voice = AVSpeechSynthesisVoice(language: bcp47(language))
        super.init()
        synthesizer.delegate = self
    }

    func speak(_ text: String) {
        guard let voice else { return }
        let clean = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !clean.isEmpty else { return }
        // Live speech is more useful than a growing queue of stale sentences.
        if synthesizer.isSpeaking {
            synthesizer.stopSpeaking(at: .immediate)
        }
        let utterance = AVSpeechUtterance(string: clean)
        utterance.voice = voice
        utterance.rate = AVSpeechUtteranceDefaultSpeechRate
        utterance.pitchMultiplier = 1.0
        utterance.volume = 1.0
        synthesizer.speak(utterance)
    }

    func finish() {
        synthesizer.stopSpeaking(at: .immediate)
    }
}

struct TapFailure: Error, CustomStringConvertible {
    let description: String
}

final class ProcessTapCapture {
    private(set) var tapID = AudioObjectID(kAudioObjectUnknown)
    private(set) var aggregateID = AudioObjectID(kAudioObjectUnknown)
    private var ioProcID: AudioDeviceIOProcID?
    private(set) var format = AudioStreamBasicDescription()
    private let queue = DispatchQueue(label: "com.livelens.audio.io", qos: .userInteractive)
    private let onFrames: (UnsafeMutablePointer<AudioBufferList>) -> Void
    private var started = false

    init(excludePID: pid_t?, onFrames: @escaping (UnsafeMutablePointer<AudioBufferList>) -> Void) throws {
        self.onFrames = onFrames
        let description: CATapDescription
        if let excludePID {
            let processObject = try Self.processObject(for: excludePID)
            description = CATapDescription(stereoGlobalTapButExcludeProcesses: [processObject])
        } else {
            // Diagnostic probe: include this process's own test sound so the
            // callback works even on a completely quiet desktop.
            description = CATapDescription(stereoGlobalTapButExcludeProcesses: [])
        }
        description.name = "LiveLens System Audio"
        description.isPrivate = true
        description.muteBehavior = CATapMuteBehavior.unmuted

        var tap = AudioObjectID(kAudioObjectUnknown)
        let tapStatus = AudioHardwareCreateProcessTap(description, &tap)
        guard tapStatus == noErr, tap != AudioObjectID(kAudioObjectUnknown) else {
            throw TapFailure(description: "AudioHardwareCreateProcessTap failed (\(tapStatus))")
        }
        tapID = tap

        var tapFormat = AudioStreamBasicDescription()
        var formatSize = UInt32(MemoryLayout<AudioStreamBasicDescription>.size)
        var formatAddress = AudioObjectPropertyAddress(
            mSelector: kAudioTapPropertyFormat,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        let formatStatus = AudioObjectGetPropertyData(tapID, &formatAddress, 0, nil, &formatSize, &tapFormat)
        guard formatStatus == noErr else {
            cleanup()
            throw TapFailure(description: "Cannot read tap format (\(formatStatus))")
        }
        let isFloat = (tapFormat.mFormatFlags & kAudioFormatFlagIsFloat) != 0
        guard tapFormat.mFormatID == kAudioFormatLinearPCM, isFloat, tapFormat.mBitsPerChannel == 32,
              tapFormat.mChannelsPerFrame > 0, tapFormat.mSampleRate > 0 else {
            cleanup()
            throw TapFailure(description:
                "Unsupported tap format id=\(tapFormat.mFormatID) flags=0x\(String(tapFormat.mFormatFlags, radix: 16))")
        }
        format = tapFormat

        let aggregateUID = "com.livelens.capture.\(UUID().uuidString)"
        let aggregateDescription: [String: Any] = [
            kAudioAggregateDeviceNameKey: "LiveLens Capture",
            kAudioAggregateDeviceUIDKey: aggregateUID,
            kAudioAggregateDeviceMainSubDeviceKey: "",
            kAudioAggregateDeviceIsPrivateKey: true,
            kAudioAggregateDeviceIsStackedKey: false,
            kAudioAggregateDeviceTapAutoStartKey: true,
            kAudioAggregateDeviceSubDeviceListKey: [],
            kAudioAggregateDeviceTapListKey: [[
                kAudioSubTapDriftCompensationKey: true,
                kAudioSubTapUIDKey: description.uuid.uuidString,
            ]],
        ]
        var aggregate = AudioObjectID(kAudioObjectUnknown)
        let aggregateStatus = AudioHardwareCreateAggregateDevice(
            aggregateDescription as CFDictionary, &aggregate
        )
        guard aggregateStatus == noErr, aggregate != AudioObjectID(kAudioObjectUnknown) else {
            cleanup()
            throw TapFailure(description: "AudioHardwareCreateAggregateDevice failed (\(aggregateStatus))")
        }
        aggregateID = aggregate
    }

    deinit { cleanup() }

    static private func processObject(for pid: pid_t) throws -> AudioObjectID {
        var translated = AudioObjectID(kAudioObjectUnknown)
        var pidValue = pid
        var valueSize = UInt32(MemoryLayout<AudioObjectID>.size)
        var address = AudioObjectPropertyAddress(
            mSelector: fourcc("id2p"),
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        let status = AudioObjectGetPropertyData(
            AudioObjectID(kAudioObjectSystemObject), &address,
            UInt32(MemoryLayout<pid_t>.size), &pidValue, &valueSize, &translated
        )
        guard status == noErr, translated != AudioObjectID(kAudioObjectUnknown) else {
            throw TapFailure(description: "Cannot resolve this process for audio exclusion (\(status))")
        }
        return translated
    }

    func start() throws {
        guard !started else { return }
        let callback: AudioDeviceIOBlock = { [weak self] _, inputData, _, _, _ in
            guard let self else { return }
            // AudioDeviceIOBlock supplies a const pointer; Core Audio owns it
            // for the duration of the callback, so no write occurs through it.
            let mutable = UnsafeMutablePointer(mutating: inputData)
            self.onFrames(mutable)
        }
        var proc: AudioDeviceIOProcID?
        let createStatus = AudioDeviceCreateIOProcIDWithBlock(&proc, aggregateID, queue, callback)
        guard createStatus == noErr, let proc else {
            throw TapFailure(description: "AudioDeviceCreateIOProcIDWithBlock failed (\(createStatus))")
        }
        ioProcID = proc
        let startStatus = AudioDeviceStart(aggregateID, proc)
        guard startStatus == noErr else {
            throw TapFailure(description: "AudioDeviceStart failed (\(startStatus))")
        }
        started = true
    }

    func stop() {
        guard started else { return }
        if let proc = ioProcID {
            AudioDeviceStop(aggregateID, proc)
        }
        started = false
    }

    func cleanup() {
        stop()
        if let proc = ioProcID {
            AudioDeviceDestroyIOProcID(aggregateID, proc)
            ioProcID = nil
        }
        if aggregateID != AudioObjectID(kAudioObjectUnknown) {
            AudioHardwareDestroyAggregateDevice(aggregateID)
            aggregateID = AudioObjectID(kAudioObjectUnknown)
        }
        if tapID != AudioObjectID(kAudioObjectUnknown) {
            AudioHardwareDestroyProcessTap(tapID)
            tapID = AudioObjectID(kAudioObjectUnknown)
        }
    }
}

func writeCaptureFrames(
    _ inputData: UnsafeMutablePointer<AudioBufferList>,
    format: AudioStreamBasicDescription,
    writer: @escaping (UnsafeRawPointer, Int) -> Bool
) -> Bool {
    let list = UnsafeMutableAudioBufferListPointer(inputData)
    let channels = Int(format.mChannelsPerFrame)
    let nonInterleaved = (format.mFormatFlags & kAudioFormatFlagIsNonInterleaved) != 0
    if !nonInterleaved {
        guard list.count >= 1 else { return true }
        let buffer = list[0]
        guard let data = buffer.mData, buffer.mDataByteSize > 0 else { return true }
        return writer(UnsafeRawPointer(data), Int(buffer.mDataByteSize))
    }
    guard list.count >= channels, channels > 0 else { return true }
    let frames = Int(list[0].mDataByteSize) / MemoryLayout<Float>.size
    guard frames > 0 else { return true }
    var interleaved = [Float](repeating: 0, count: frames * channels)
    for channel in 0..<channels {
        guard let raw = list[channel].mData else { continue }
        let source = raw.assumingMemoryBound(to: Float.self)
        let count = min(frames, Int(list[channel].mDataByteSize) / MemoryLayout<Float>.size)
        for frame in 0..<count {
            interleaved[frame * channels + channel] = source[frame]
        }
    }
    return interleaved.withUnsafeBytes { raw in
        writer(raw.baseAddress!, raw.count)
    }
}

func availableVoices() -> [[String: String]] {
    return AVSpeechSynthesisVoice.speechVoices().map { voice in
        [
            "language": voice.language,
            "name": voice.name,
            "identifier": voice.identifier,
        ]
    }
}

func runProbe() -> Int32 {
    let firstFrame = DispatchSemaphore(value: 0)
    do {
        let capture = try ProcessTapCapture(excludePID: nil) { _ in
            firstFrame.signal()
        }
        defer { capture.cleanup() }
        try capture.start()
        var player: AVAudioPlayer?
        let probeURL = URL(fileURLWithPath: "/System/Library/Sounds/Tink.aiff")
        if let sound = try? AVAudioPlayer(contentsOf: probeURL) {
            sound.volume = 0.02
            player = sound
            sound.play()
        }
        if firstFrame.wait(timeout: .now() + 3.0) == .success {
            logError("TAP_OK rate=\(capture.format.mSampleRate) channels=\(capture.format.mChannelsPerFrame)")
            return 0
        }
        player?.stop()
        logError("TAP_ERROR no audio callback arrived")
        return 1
    } catch {
        logError("TAP_ERROR \(error)")
        return 1
    }
}

func runBridge(language: String) -> Int32 {
    signal(SIGPIPE, SIG_IGN)
    let finished = DispatchSemaphore(value: 0)
    let voiceReady = DispatchSemaphore(value: 0)
    var voiceName: String?
    let commands = DispatchQueue(label: "com.livelens.audio.commands", qos: .userInitiated)
    commands.async {
        let speech = SpeechOutput(language: language)
        voiceName = speech.voiceName
        voiceReady.signal()
        while let line = readLine(strippingNewline: true) {
            speech.speak(line)
        }
        speech.finish()
        finished.signal()
    }
    voiceReady.wait()
    if voiceName == nil {
        logError("NO_VOICE \(language)")
    }

    var failedWrite = false
    let capture: ProcessTapCapture
    do {
        capture = try ProcessTapCapture(excludePID: getpid()) { input in
            if failedWrite { return }
            let ok = writeCaptureFrames(input, format: captureFormat) { pointer, count in
                let result = writeAll(STDOUT_FILENO, pointer, count)
                if !result { failedWrite = true }
                return result
            }
            if !ok { finished.signal() }
        }
    } catch {
        logError("AUDIO_ERROR \(error)")
        return 3
    }
    captureFormat = capture.format
    defer { capture.cleanup() }

    let header: [String: Any] = [
        "version": 1,
        "format": "f32le",
        "rate": capture.format.mSampleRate,
        "channels": capture.format.mChannelsPerFrame,
        "voice": voiceName ?? NSNull(),
        "language": language,
    ]
    guard let text = jsonLine(header), writeText(STDOUT_FILENO, text) else {
        logError("AUDIO_ERROR cannot write protocol header")
        return 4
    }
    do {
        try capture.start()
    } catch {
        logError("AUDIO_ERROR \(error)")
        return 3
    }
    while finished.wait(timeout: .now() + 0.2) == .timedOut {
        if failedWrite { break }
    }
    return 0
}

// Kept as a file-scope reference so the real-time callback never needs to
// capture a mutable Swift variable with concurrency checking.
private var captureFormat = AudioStreamBasicDescription()

setvbuf(stdout, nil, _IONBF, 0)
let arguments = CommandLine.arguments
if arguments.count >= 2 && arguments[1] == "--probe" {
    exit(runProbe())
}
if arguments.count >= 2 && arguments[1] == "--voices" {
    if let line = jsonLine(["voices": availableVoices()]) {
        _ = writeText(STDOUT_FILENO, line)
        exit(0)
    }
    exit(1)
}
let language = arguments.count >= 2 ? arguments[1] : "en"
exit(runBridge(language: language))
