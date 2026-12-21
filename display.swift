import Foundation
import CoreGraphics
import ImageIO

// Keep only summary statistics. Sample the interior to exclude the status bar.
let url = URL(fileURLWithPath: CommandLine.arguments[1])
let source = CGImageSourceCreateWithURL(url as CFURL, nil)!
let image = CGImageSourceCreateImageAtIndex(source, 0, nil)!
let w = 240, h = 240
let canvas = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8,
                       bytesPerRow: w * 4, space: CGColorSpaceCreateDeviceRGB(),
                       bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue | CGBitmapInfo.byteOrder32Big.rawValue)!
canvas.draw(image, in: CGRect(x: 0, y: 0, width: CGFloat(w), height: CGFloat(h)))
let pixels = canvas.data!.assumingMemoryBound(to: UInt8.self)
print("Simulator display pixels", image.width, image.height)
for (name, range) in [("left", 8..<44), ("center", 44..<196), ("right", 196..<232)] {
    var count = 0, black = 0, white = 0
    var colors = Set<Int>()
    for y in 30..<210 {
        for x in range {
            let i = 4 * (y * w + x)
            let r = Int(pixels[i]), g = Int(pixels[i + 1]), b = Int(pixels[i + 2])
            if max(r, g, b) < 8 { black += 1 }
            if min(r, g, b) > 247 { white += 1 }
            colors.insert((r / 16) * 256 + (g / 16) * 16 + (b / 16))
            count += 1
        }
    }
    print(name, "samples", count, "near-black", black, "near-white", white, "distinct 12-bit colors", colors.count)
}
