// Draws the app icon: an eye with a robot antenna, reading an open book. Usage: icon <size> <file.png>
import Cocoa
let n = Int(CommandLine.arguments[1])!, s = CGFloat(n) / 1024
let small = n <= 64  // leave out detail that would only blur
let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: n, pixelsHigh: n, bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
NSGraphicsContext.current!.cgContext.scaleBy(x: s, y: s)
func rgb(_ hex: Int) -> NSColor {
    NSColor(srgbRed: CGFloat(hex >> 16 & 255) / 255, green: CGFloat(hex >> 8 & 255) / 255, blue: CGFloat(hex & 255) / 255, alpha: 1)
}
func pt(_ x: CGFloat, _ y: CGFloat) -> NSPoint { NSPoint(x: x, y: y) }
func circle(_ x: CGFloat, _ y: CGFloat, _ r: CGFloat) -> NSBezierPath { NSBezierPath(ovalIn: NSRect(x: x - r, y: y - r, width: 2 * r, height: 2 * r)) }
let green = rgb(0x17614F), paper = rgb(0xF7F2E4)

green.setFill()
NSBezierPath(roundedRect: NSRect(x: 100, y: 100, width: 824, height: 824), xRadius: 185, yRadius: 185).fill()

// Book: two flat pages with a gap for the spine.
let drop: CGFloat = 82
let gap: CGFloat = small ? 20 : 13
paper.setFill()
for side in [CGFloat(-1), 1] {
    func p(_ x: CGFloat, _ y: CGFloat) -> NSPoint { pt(512 + side * x, y + drop) }
    let page = NSBezierPath()
    page.move(to: p(gap, 162))
    page.curve(to: p(352, 204), controlPoint1: p(100, 226), controlPoint2: p(236, 232))
    page.line(to: p(352, 676))
    page.curve(to: p(gap, 634), controlPoint1: p(236, 704), controlPoint2: p(100, 698))
    page.close()
    page.lineJoinStyle = .round
    page.fill()
}

// Eye and antenna, one solid shape with the iris cut out. The paper edge keeps the spine clear of it.
let mid: CGFloat = 498
let eye = NSBezierPath()
eye.move(to: pt(296, mid))
eye.curve(to: pt(728, mid), controlPoint1: pt(404, mid + 164), controlPoint2: pt(620, mid + 164))
eye.curve(to: pt(296, mid), controlPoint1: pt(620, mid - 164), controlPoint2: pt(404, mid - 164))
eye.close()
eye.lineJoinStyle = .round
let stem = NSBezierPath()
stem.lineCapStyle = .round
stem.move(to: pt(512, mid + 100)); stem.line(to: pt(512, mid + 196))
let ball = circle(512, mid + 206, small ? 38 : 33)
let edge: CGFloat = small ? 22 : 20
paper.set()
eye.lineWidth = edge * 2 + 16; eye.stroke()
stem.lineWidth = 26 + edge * 2; stem.stroke()
ball.lineWidth = edge * 2; ball.stroke()
green.set()
eye.lineWidth = 16; eye.stroke(); eye.fill()
stem.lineWidth = small ? 32 : 26; stem.stroke()
ball.fill()
paper.setFill(); circle(512, mid, 88).fill()
green.setFill(); circle(512, mid, 48).fill()

try! rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: CommandLine.arguments[2]))
