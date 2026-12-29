// scan <photoDir> <thumbDir> <catalog.json>: metadata, faces, sharpness and similarity of every photo in a folder and below.
// A photo is named by its path relative to the folder.
import CoreGraphics
import Foundation
import ImageIO
import UniformTypeIdentifiers
import Vision

struct Photo: Codable {
    var name: String
    var time: Double          // seconds; camera clock, or the file date when EXIF has none
    var dated: Bool
    var width = 0, height = 0 // as displayed, orientation applied
    var aesthetic = 0.0
    var faces: [[Double]] = [] // x, y, w, h (fractions, top-left origin), capture quality, eye openness (-1 unknown), sharpness
    var distances: [Double] = [] // to the previous frames in shooting order, nearest first
    var error: String?
}

let extensions: Set<String> = ["jpg", "jpeg", "heic", "heif", "png"]
let args = CommandLine.arguments
guard args.count == 4 else { fputs("usage: scan <photoDir> <thumbDir> <catalog.json>\n", stderr); exit(2) }
let dir = URL(fileURLWithPath: args[1]), thumbs = URL(fileURLWithPath: args[2])

let clock = DateFormatter()
clock.locale = Locale(identifier: "en_US_POSIX")
clock.timeZone = TimeZone(identifier: "UTC")
clock.dateFormat = "yyyy:MM:dd HH:mm:ss"

func describe(_ name: String) -> Photo {
    let url = dir.appendingPathComponent(name)
    let changed = (try? url.resourceValues(forKeys: [.contentModificationDateKey]))?.contentModificationDate
    var p = Photo(name: name, time: changed?.timeIntervalSince1970 ?? 0, dated: false)
    guard let s = CGImageSourceCreateWithURL(url as CFURL, nil),
          let props = CGImageSourceCopyPropertiesAtIndex(s, 0, nil) as? [String: Any],
          let w = props["PixelWidth"] as? Int, let h = props["PixelHeight"] as? Int else {
        p.error = "unreadable"
        return p
    }
    let turned = (props["Orientation"] as? Int ?? 1) >= 5
    (p.width, p.height) = turned ? (h, w) : (w, h)
    let exif = props["{Exif}"] as? [String: Any] ?? [:]
    if let text = exif["DateTimeOriginal"] as? String, let date = clock.date(from: text) {
        p.time = date.timeIntervalSince1970 + (Double("0." + (exif["SubsecTimeOriginal"] as? String ?? "0")) ?? 0)
        p.dated = true
    }
    return p
}

@Sendable func thumbnail(_ url: URL, _ size: Int) -> CGImage? {
    guard let s = CGImageSourceCreateWithURL(url as CFURL, nil) else { return nil }
    return CGImageSourceCreateThumbnailAtIndex(s, 0, [
        kCGImageSourceCreateThumbnailFromImageAlways: true,
        kCGImageSourceCreateThumbnailWithTransform: true,
        kCGImageSourceThumbnailMaxPixelSize: size,
    ] as CFDictionary)
}

@Sendable func save(_ image: CGImage, _ url: URL) {
    guard let d = CGImageDestinationCreateWithURL(url as CFURL, UTType.jpeg.identifier as CFString, 1, nil) else { return }
    CGImageDestinationAddImage(d, image, [kCGImageDestinationLossyCompressionQuality: 0.85] as CFDictionary)
    CGImageDestinationFinalize(d)
}

// Variance of the Laplacian on a crop resampled to a fixed size, so faces of different sizes compare.
@Sendable func sharpness(_ image: CGImage, _ rect: CGRect) -> Double {
    guard let crop = image.cropping(to: rect) else { return 0 }
    let n = 160
    var px = [UInt8](repeating: 0, count: n * n)
    let drawn = px.withUnsafeMutableBytes { b -> Bool in
        guard let ctx = CGContext(data: b.baseAddress, width: n, height: n, bitsPerComponent: 8, bytesPerRow: n,
                                  space: CGColorSpaceCreateDeviceGray(), bitmapInfo: 0) else { return false }
        ctx.interpolationQuality = .high
        ctx.draw(crop, in: CGRect(x: 0, y: 0, width: n, height: n))
        return true
    }
    guard drawn else { return 0 }
    var sum = 0.0, squares = 0.0, count = 0.0
    for y in 1..<(n - 1) { for x in 1..<(n - 1) {
        let i = y * n + x
        let v = Double(4 * Int(px[i]) - Int(px[i - 1]) - Int(px[i + 1]) - Int(px[i - n]) - Int(px[i + n]))
        sum += v; squares += v * v; count += 1
    } }
    return squares / count - (sum / count) * (sum / count)
}

@Sendable func openness(_ eye: VNFaceLandmarkRegion2D?, _ box: CGRect) -> Double? {
    guard let p = eye?.normalizedPoints, p.count > 3 else { return nil }
    let xs = p.map { Double($0.x) * box.width }, ys = p.map { Double($0.y) * box.height }
    let width = xs.max()! - xs.min()!
    return width > 0 ? (ys.max()! - ys.min()!) / width : nil
}

func analyse(_ p: inout Photo) -> VNFeaturePrintObservation? {
    let url = dir.appendingPathComponent(p.name)
    guard let image = thumbnail(url, 2000), let small = thumbnail(url, 1000) else { p.error = "unreadable"; return nil }
    let target = thumbs.appendingPathComponent(p.name + ".jpg")
    try? FileManager.default.createDirectory(at: target.deletingLastPathComponent(), withIntermediateDirectories: true)
    save(small, target)
    let print = VNGenerateImageFeaturePrintRequest(), taste = VNCalculateImageAestheticsScoresRequest()
    let quality = VNDetectFaceCaptureQualityRequest(), marks = VNDetectFaceLandmarksRequest()
    do { try VNImageRequestHandler(cgImage: image, options: [:]).perform([print, taste, quality, marks]) }
    catch { p.error = "vision: \(error.localizedDescription)"; return nil }
    let W = CGFloat(image.width), H = CGFloat(image.height)
    for f in marks.results ?? [] {
        let b = f.boundingBox
        let box = CGRect(x: b.minX * W, y: (1 - b.maxY) * H, width: b.width * W, height: b.height * H)
        let overlap = { (q: VNFaceObservation) -> CGFloat in
            let i = q.boundingBox.intersection(b)
            return i.isNull ? 0 : i.width * i.height
        }
        let same = (quality.results ?? []).max { overlap($0) < overlap($1) }
        let score = same.map { overlap($0) > 0 ? Double($0.faceCaptureQuality ?? 0) : 0 } ?? 0
        let eyes = [openness(f.landmarks?.leftEye, box), openness(f.landmarks?.rightEye, box)].compactMap { $0 }
        p.faces.append([b.minX, 1 - b.maxY, b.width, b.height].map { Double($0) }
                       + [score, eyes.isEmpty ? -1 : eyes.reduce(0, +) / Double(eyes.count), sharpness(image, box)])
    }
    p.aesthetic = Double(taste.results?.first?.overallScore ?? 0)
    return print.results?.first
}

// Skipped whole: hidden folders, our own output, and photo libraries, whose files are thumbnails and caches as well.
func photoPaths() -> [String] {
    guard let walk = FileManager.default.enumerator(atPath: args[1]) else { return [] }
    var found: [String] = []
    while let path = walk.nextObject() as? String {
        let last = (path as NSString).lastPathComponent, kind = (path as NSString).pathExtension.lowercased()
        if last.hasPrefix(".") || last == "_отбор" || kind == "photoslibrary" { walk.skipDescendants() }
        else if extensions.contains(kind) { found.append(path) }
    }
    return found
}

let names = photoPaths()
var photos = names.map(describe).sorted { ($0.time, $0.name) < ($1.time, $1.name) }
var prints = [VNFeaturePrintObservation?](repeating: nil, count: photos.count)
let lock = NSLock(), slots = DispatchSemaphore(value: 6), group = DispatchGroup()

for i in photos.indices where photos[i].error == nil {
    slots.wait()
    var p = photos[i]
    DispatchQueue.global().async(group: group) {
        autoreleasepool {
            let found = analyse(&p)
            lock.lock(); photos[i] = p; prints[i] = found; lock.unlock()
        }
        slots.signal()
    }
}
group.wait()

for i in photos.indices {
    for j in stride(from: i - 1, through: max(0, i - 12), by: -1) where j >= 0 {
        var d: Float = 99
        if let a = prints[i], let b = prints[j] { try? a.computeDistance(&d, to: b) }
        photos[i].distances.append(Double(d))
    }
}
try JSONEncoder().encode(photos).write(to: URL(fileURLWithPath: args[3]), options: .atomic)
