// Print the Live Text transcript of an image, like iPhone 「テキスト認識表示」→「すべてをコピー」.
// macOS only, local evaluation only. usage: swift live_text_transcribe.swift <image>
import AppKit
import Foundation
import VisionKit

guard CommandLine.arguments.count > 1 else {
    FileHandle.standardError.write("usage: live_text_transcribe.swift <image>\n".data(using: .utf8)!)
    exit(2)
}
let url = URL(fileURLWithPath: CommandLine.arguments[1])
guard let image = NSImage(contentsOf: url) else {
    FileHandle.standardError.write("cannot open image\n".data(using: .utf8)!)
    exit(1)
}

let semaphore = DispatchSemaphore(value: 0)
var exitCode: Int32 = 0
Task { @MainActor in
    do {
        let analyzer = ImageAnalyzer()
        let configuration = ImageAnalyzer.Configuration([.text])
        let analysis = try await analyzer.analyze(image, orientation: .up, configuration: configuration)
        print(analysis.transcript)
    } catch {
        FileHandle.standardError.write("analysis failed: \(error)\n".data(using: .utf8)!)
        exitCode = 1
    }
    semaphore.signal()
}
while semaphore.wait(timeout: .now()) == .timedOut {
    RunLoop.main.run(until: Date().addingTimeInterval(0.05))
}
exit(exitCode)
