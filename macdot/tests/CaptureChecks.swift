// Build together with Capture.swift. No stream is started and no TCC call is made.
import Foundation
import AVFoundation
import ScreenCaptureKit

@main
struct CaptureChecks {
    static func main() throws {
        let bounds = CGRect(x: 0, y: 0, width: 2240, height: 1260)
        let crop = CGRect(x: 42, y: 96, width: 103, height: 27)
        for rect in [crop, bounds] {
            for video in [false, true] {
                for audio in [false, true] {
                    let plan = CapturePlan(rect: rect, video: video, audio: audio, intervalMS: 480)
                    precondition(plan.valid(for: bounds) == (video || audio))
                    let c = plan.configuration()
                    precondition(c.excludesCurrentProcessAudio && c.capturesAudio == audio)
                    if #available(macOS 15.0, *) { precondition(!c.captureMicrophone) }
                    precondition(!c.showsCursor && c.sampleRate == 16000 && c.channelCount == 1)
                    if video { precondition(c.sourceRect == rect && c.width == Int(rect.width)) }
                }
            }
        }
        let bad = CapturePlan(rect: crop.offsetBy(dx: -100, dy: 0), video: true, audio: false, intervalMS: 480)
        precondition(!bad.valid(for: bounds))
        let plan = CapturePlan(rect: crop, video: true, audio: false, intervalMS: 480)
        let w = Int(crop.width), h = Int(crop.height)
        var frame: CVPixelBuffer?
        let options = [kCVPixelBufferBytesPerRowAlignmentKey: 128] as CFDictionary
        precondition(CVPixelBufferCreate(nil, w, h, kCVPixelFormatType_32BGRA, options, &frame) == 0)
        let pixel = frame!
        precondition(CVPixelBufferLockBaseAddress(pixel, []) == 0)
        let stride = CVPixelBufferGetBytesPerRow(pixel)
        for row in 0..<h {
            let addr = CVPixelBufferGetBaseAddress(pixel)! + row * stride
            memset(addr, Int32(row), w * 4)
            memset(addr + w * 4, 0xff, stride - w * 4)
        }
        CVPixelBufferUnlockBaseAddress(pixel, [])
        var dst = [UInt8](repeating: 0, count: w * h * 4)
        try dst.withUnsafeMutableBytes { data in
            try copyVideo(pixel, plan: plan, into: data.baseAddress!, capacity: data.count)
            do {
                try copyVideo(pixel, plan: plan, into: data.baseAddress!, capacity: data.count - 1)
                fatalError("Accepted undersized buffer")
            } catch InputError.videoFormat {}
        }
        for i in dst.indices { precondition(dst[i] == UInt8(i / (w * 4))) }

        for channels in 1...2 {
            for interleaved in [true, false] {
                let format = AVAudioFormat(commonFormat: .pcmFormatFloat32, sampleRate: 16000,
                                           channels: UInt32(channels), interleaved: interleaved)!
                let pcm = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: 320)!
                pcm.frameLength = 320
                for i in 0..<320 {
                    for channel in 0..<channels {
                        let target = pcm.floatChannelData![interleaved ? 0 : channel]
                        target[interleaved ? i * channels + channel : i] = channel == 0 ? 0.25 : 0.75
                    }
                }
                var sample: CMSampleBuffer?
                let rc = CMAudioSampleBufferCreateWithPacketDescriptions(
                    allocator: kCFAllocatorDefault, dataBuffer: nil, dataReady: false,
                    makeDataReadyCallback: nil, refcon: nil, formatDescription: format.formatDescription,
                    sampleCount: 320, presentationTimeStamp: .zero, packetDescriptions: nil,
                    sampleBufferOut: &sample)
                precondition(rc == 0)
                let status = CMSampleBufferSetDataBufferFromAudioBufferList(
                    sample!, blockBufferAllocator: nil, blockBufferMemoryAllocator: nil, flags: 0,
                    bufferList: pcm.audioBufferList)
                precondition(status == 0)
                precondition(CMSampleBufferSetDataReady(sample!) == 0)
                let result = try monoPCM(sample!)
                precondition(result.rate == 16000 && result.samples.count == 320)
                precondition(result.samples.allSatisfy { $0 == (channels == 1 ? 0.25 : 0.5) })
            }
        }
        print("PASS: screen/audio configuration, crop, bounds, padded BGRA and 4 PCM layouts")
    }
}
