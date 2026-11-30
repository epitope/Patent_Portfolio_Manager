import Foundation
import ImageIO
import Vision

struct OCRFailure: Error, CustomStringConvertible {
    let description: String
}

func performVisionOCR(cgImage: CGImage) throws -> [String: Any] {
    var recognizedLines: [String] = []
    var confidenceSum: Double = 0.0
    var requestError: Error?

    let request = VNRecognizeTextRequest { req, err in
        if let err = err {
            requestError = err
            return
        }
        guard let observations = req.results as? [VNRecognizedTextObservation] else { return }
        for obs in observations {
            if let candidate = obs.topCandidates(1).first {
                let text = candidate.string.trimmingCharacters(in: .whitespacesAndNewlines)
                if !text.isEmpty {
                    recognizedLines.append(text)
                    confidenceSum += Double(candidate.confidence)
                }
            }
        }
    }
    request.recognitionLevel = .accurate
    request.usesLanguageCorrection = true
    if #available(macOS 13.0, *) {
        request.automaticallyDetectsLanguage = true
    }

    let handler = VNImageRequestHandler(cgImage: cgImage, options: [:])
    try handler.perform([request])
    if let err = requestError {
        throw err
    }

    let avgConfidence = recognizedLines.isEmpty ? 0.0 : (confidenceSum / Double(recognizedLines.count))
    return [
        "text": recognizedLines.joined(separator: "\n"),
        "lines": recognizedLines,
        "avg_confidence": (avgConfidence * 1000.0).rounded() / 1000.0,
    ]
}

func runOCR(imagePath: String) throws -> [String: Any] {
    let url = URL(fileURLWithPath: imagePath)
    guard let source = CGImageSourceCreateWithURL(url as CFURL, nil),
          let cgImage = CGImageSourceCreateImageAtIndex(source, 0, nil) else {
        throw OCRFailure(description: "Unable to load image at \(imagePath)")
    }
    return try performVisionOCR(cgImage: cgImage)
}

guard CommandLine.arguments.count >= 2 else {
    FileHandle.standardError.write("Usage: vision_ocr <image_path>\n".data(using: .utf8)!)
    exit(2)
}

do {
    let result = try runOCR(imagePath: CommandLine.arguments[1])
    let jsonData = try JSONSerialization.data(withJSONObject: result, options: [])
    if let jsonStr = String(data: jsonData, encoding: .utf8) {
        print(jsonStr)
    }
} catch {
    FileHandle.standardError.write("OCR Error: \(error)\n".data(using: .utf8)!)
    exit(1)
}
