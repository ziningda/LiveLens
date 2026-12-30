// In-process ScreenCaptureKit adapter. No output URLs, files, microphone or networking.
// Python polls a bounded mailbox. Native completion handlers never enter the interpreter.
import Foundation
import CoreGraphics
import CoreMedia
import CoreVideo
import ScreenCaptureKit

struct CapturePlan {
    let rect: CGRect
    let video, audio: Bool
    let intervalMS: Int32

    func valid(for bounds: CGRect) -> Bool {
        (video || audio) && (!video || (rect.width >= 16 && rect.height >= 10 && bounds.contains(rect)))
    }

    func configuration() -> SCStreamConfiguration {
        let c = SCStreamConfiguration()
        c.showsCursor = false
        c.queueDepth = 3
        c.pixelFormat = kCVPixelFormatType_32BGRA
        // In sound-only mode there is no .screen receiver. SCK still needs a display filter.
        c.width = video ? Int(rect.width) : 2
        c.height = video ? Int(rect.height) : 2
        if video { c.sourceRect = rect }  // Top-left origin, points, on the primary display.
        c.minimumFrameInterval = CMTime(value: video ? Int64(max(100, intervalMS)) : 1000,
                                        timescale: 1000)
        c.capturesAudio = audio
        c.excludesCurrentProcessAudio = true
        c.sampleRate = 16000
        c.channelCount = 1
        if #available(macOS 15.0, *) { c.captureMicrophone = false }
        return c
    }
}

enum InputError: LocalizedError {
    case audioFormat, videoFormat, permission, bounds, filter
    var errorDescription: String? {
        switch self {
        case .audioFormat: return "系统声音格式已变化，请检查输出设备后重新开始。"
        case .videoFormat: return "画面尺寸或格式已变化，请重新选择画面。"
        case .permission: return "需要在系统设置中允许屏幕与系统音频录制，再重新打开映译。"
        case .bounds: return "主屏幕已变化或选区越界，请重新选择画面。"
        case .filter: return "无法从画面中排除映译，请显示主面板后重试。"
        }
    }
}

func copyVideo(_ frame: CVPixelBuffer, plan: CapturePlan, into dest: UnsafeMutableRawPointer,
               capacity: Int) throws {
    let w = CVPixelBufferGetWidth(frame), h = CVPixelBufferGetHeight(frame)
    let stride = CVPixelBufferGetBytesPerRow(frame)
    guard plan.video, w == Int(plan.rect.width), h == Int(plan.rect.height),
          CVPixelBufferGetPixelFormatType(frame) == kCVPixelFormatType_32BGRA,
          stride >= w * 4, capacity >= w * h * 4,
          CVPixelBufferLockBaseAddress(frame, .readOnly) == kCVReturnSuccess else {
        throw InputError.videoFormat
    }
    defer { CVPixelBufferUnlockBaseAddress(frame, .readOnly) }
    guard let base = CVPixelBufferGetBaseAddress(frame) else { throw InputError.videoFormat }
    // Never include pixel buffer row padding.
    for y in 0..<h { memcpy(dest + y * w * 4, base + y * stride, w * 4) }
}

func monoPCM(_ buffer: CMSampleBuffer) throws -> (rate: Int32, samples: [Float]) {
    guard let format = buffer.formatDescription,
          let spec = CMAudioFormatDescriptionGetStreamBasicDescription(format)?.pointee,
          spec.mFormatID == kAudioFormatLinearPCM,
          spec.mFormatFlags & kAudioFormatFlagIsFloat != 0, spec.mBitsPerChannel == 32,
          (1...2).contains(spec.mChannelsPerFrame), (8000...96000).contains(spec.mSampleRate),
          (1...16384).contains(buffer.numSamples) else { throw InputError.audioFormat }
    let count = buffer.numSamples
    let channels = Int(spec.mChannelsPerFrame)
    var result = [Float](repeating: 0, count: count)
    try buffer.withAudioBufferList { inputs, _ in
        var used = 0
        // ScreenCaptureKit normally returns one non-interleaved buffer per channel.
        for input in inputs {
            let n = Int(input.mNumberChannels)
            guard let bytes = input.mData, n > 0, used + n <= channels,
                  Int(input.mDataByteSize) >= count * n * 4 else { throw InputError.audioFormat }
            let source = bytes.assumingMemoryBound(to: Float.self)
            for i in 0..<count {
                for j in 0..<n { result[i] += source[i * n + j] / Float(channels) }
            }
            used += n
        }
        guard used == channels else { throw InputError.audioFormat }
    }
    return (Int32(spec.mSampleRate), result)
}

final class ScreenInput: NSObject, SCStreamOutput, SCStreamDelegate {
    let plan: CapturePlan
    let displayID = CGMainDisplayID()
    let bounds = CGDisplayBounds(CGMainDisplayID())
    private let condition = NSCondition()
    private var closed = false
    private var current: SCStream?
    private var failure: String?
    private var frame: CVPixelBuffer?
    private var sounds: [CMSampleBuffer] = []
    private var dropped = false
    // Accessed only by the single poller, never from a SCK callback.
    private var preflightDeadline = DispatchTime.now() + .seconds(1)

    let fixturePID: Int32?
    init(_ plan: CapturePlan, fixturePID: Int32? = nil) {
        self.plan = plan
        self.fixturePID = fixturePID
    }

    func begin() async {
        do {
            guard !condition.withLock({ closed }) else { return }
            guard plan.valid(for: bounds), displayID == CGMainDisplayID() else { throw InputError.bounds }
            // UI is solely responsible for requesting consent. Never initiate a prompt here.
            guard CGPreflightScreenCaptureAccess() else { throw InputError.permission }
            let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: false)
            guard let display = content.displays.first(where: { $0.displayID == displayID }),
                  display.frame == bounds, displayID == CGMainDisplayID(),
                  bounds == CGDisplayBounds(displayID) else { throw InputError.bounds }
            let mine = content.applications.filter { $0.processID == getpid() }
            guard !mine.isEmpty else { throw InputError.filter }
            let filter: SCContentFilter
            if let pid = fixturePID {
                // The opt-in hardware check must never fall back to a desktop
                // crop, even if a different app obscures the test card.
                let cards = content.windows.filter {
                    $0.owningApplication?.processID == pid && $0.isOnScreen &&
                    $0.title == "LiveLens Mac Dot · News Fixture" && $0.frame == plan.rect
                }
                guard pid > 1, pid != getpid(), cards.count == 1,
                      plan.video, !plan.audio else { throw InputError.filter }
                filter = SCContentFilter(display: display, including: cards)
            } else {
                filter = SCContentFilter(display: display, excludingApplications: mine, exceptingWindows: [])
            }
            let stream = SCStream(filter: filter, configuration: plan.configuration(), delegate: self)
            if plan.video {
                try stream.addStreamOutput(self, type: .screen, sampleHandlerQueue: DispatchQueue(label: "macdot.video"))
            }
            if plan.audio {
                try stream.addStreamOutput(self, type: .audio, sampleHandlerQueue: DispatchQueue(label: "macdot.audio"))
            }
            guard !condition.withLock({ closed }) else { return }
            try await stream.startCapture()
            // A stop or layer change can race with either await.
            let abort = condition.withLock {
                if closed { return true }
                current = stream
                return false
            }
            if abort { try? await stream.stopCapture() }
        } catch { fail(error) }
    }

    func close() {
        let stream = condition.withLock {
            closed = true
            frame = nil
            sounds.removeAll()
            defer { current = nil; condition.broadcast() }
            return current
        }
        if let stream { Task { try? await stream.stopCapture() } }
    }

    func fail(_ error: Error) {
        condition.withLock {
            guard !closed else { return }
            failure = error.localizedDescription
            condition.signal()
        }
    }

    func stream(_ stream: SCStream, didStopWithError error: Error) { fail(error) }

    func stream(_ stream: SCStream, didOutputSampleBuffer sample: CMSampleBuffer,
                of type: SCStreamOutputType) {
        guard sample.isValid, sample.dataReadiness == .ready else { return }
        condition.withLock {
            guard !closed, failure == nil else { return }
            switch type {
            case .screen where plan.video:
                guard let a = CMSampleBufferGetSampleAttachmentsArray(sample, createIfNecessary: false)
                          as? [[SCStreamFrameInfo: Any]],
                      let status = a.first?[.status] as? Int,
                      status == SCFrameStatus.complete.rawValue, let buffer = sample.imageBuffer else { return }
                frame = buffer
            case .audio where plan.audio:
                guard sample.numSamples > 0 else { return }
                if sounds.count >= 32 { sounds.removeAll(keepingCapacity: true); dropped = true }
                sounds.append(sample)
            default: return
            }
            condition.signal()
        }
    }

    // Wait at most 25 ms so a stopped session relinquishes its stream promptly.
    func read(into dest: UnsafeMutableRawPointer, capacity: Int, rate: UnsafeMutablePointer<Int32>) throws -> Int32 {
        condition.lock()
        if frame == nil && sounds.isEmpty && failure == nil && !closed {
            _ = condition.wait(until: Date(timeIntervalSinceNow: 0.025))
        }
        let error = failure
        let pixels = frame
        frame = nil
        var sound: CMSampleBuffer?
        if pixels == nil, !sounds.isEmpty {
            sound = sounds.removeFirst()
            if dropped { rate.pointee = -1; dropped = false }
        }
        condition.unlock()
        guard displayID == CGMainDisplayID(), bounds == CGDisplayBounds(displayID) else { throw InputError.bounds }
        if let error { return report(error, dest, capacity) }
        // SCK also signals revocation via didStopWithError. Recheck even if the
        // stream was idle when the user removed access in System Settings.
        if DispatchTime.now() >= preflightDeadline {
            guard CGPreflightScreenCaptureAccess() else { throw InputError.permission }
            preflightDeadline = DispatchTime.now() + .seconds(1)
        }
        if let pixels {
            try copyVideo(pixels, plan: plan, into: dest, capacity: capacity)
            return -1
        }
        if let sound {
            let pcm = try monoPCM(sound)
            guard pcm.samples.count * 4 <= capacity else { throw InputError.audioFormat }
            rate.pointee = rate.pointee == -1 ? -pcm.rate : pcm.rate
            pcm.samples.withUnsafeBytes { dest.copyMemory(from: $0.baseAddress!, byteCount: $0.count) }
            return Int32(pcm.samples.count)
        }
        return 0
    }
}

private func report(_ message: String, _ dest: UnsafeMutableRawPointer, _ capacity: Int) -> Int32 {
    _ = message.withCString { strlcpy(dest.assumingMemoryBound(to: CChar.self), $0, capacity) }
    return -2
}

@_cdecl("ll_start")
public func start(_ x: Int32, _ y: Int32, _ w: Int32, _ h: Int32, _ video: Int32, _ audio: Int32,
                  _ intervalMS: Int32) -> UnsafeMutableRawPointer {
    let input = ScreenInput(CapturePlan(rect: CGRect(x: Int(x), y: Int(y), width: Int(w), height: Int(h)),
                                        video: video != 0, audio: audio != 0, intervalMS: intervalMS))
    Task { await input.begin() }
    return Unmanaged.passRetained(input).toOpaque()
}

@_cdecl("ll_start_card")
public func startCard(_ x: Int32, _ y: Int32, _ w: Int32, _ h: Int32, _ pid: Int32,
                      _ intervalMS: Int32) -> UnsafeMutableRawPointer {
    let plan = CapturePlan(rect: CGRect(x: Int(x), y: Int(y), width: Int(w), height: Int(h)),
                           video: true, audio: false, intervalMS: intervalMS)
    let input = ScreenInput(plan, fixturePID: pid)
    Task { await input.begin() }
    return Unmanaged.passRetained(input).toOpaque()
}

// Return a sample count, 0 for timeout, -1 for packed BGRA or -2 for UTF-8 error.
@_cdecl("ll_read")
public func readPacket(_ handle: UnsafeMutableRawPointer, _ dest: UnsafeMutableRawPointer,
                       _ capacity: Int32, _ rate: UnsafeMutablePointer<Int32>) -> Int32 {
    autoreleasepool {
        let input = Unmanaged<ScreenInput>.fromOpaque(handle).takeUnretainedValue()
        do { return try input.read(into: dest, capacity: Int(capacity), rate: rate) }
        catch { return report(error.localizedDescription, dest, Int(capacity)) }
    }
}

@_cdecl("ll_stop")
public func stop(_ handle: UnsafeMutableRawPointer) {
    Unmanaged<ScreenInput>.fromOpaque(handle).takeRetainedValue().close()
}
