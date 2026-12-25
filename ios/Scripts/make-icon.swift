// 生成应用图标（1024×1024、不透明）。仓库里不放图片，所以图标在构建前由 Scripts/prepare.sh 运行这个脚本画出来。
// 只用 CoreGraphics 和 ImageIO，不依赖 AppKit 的图形环境（在没有界面的服务器上也能跑）。
// 用法：swift make-icon.swift <输出的 png>
import CoreGraphics
import Foundation
import ImageIO

let side = 1024

guard CommandLine.arguments.count == 2 else {
    print("usage: swift make-icon.swift <output.png>")
    exit(1)
}
guard let context = CGContext(data: nil, width: side, height: side, bitsPerComponent: 8, bytesPerRow: 0,
                              space: CGColorSpaceCreateDeviceRGB(),
                              bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue) else {
    print("couldn't create the bitmap")
    exit(2)
}

let green = CGColor(red: 0.192, green: 0.761, blue: 0.486, alpha: 1)     // 和页面顶栏同一种绿色
let white = CGColor(red: 1, green: 1, blue: 1, alpha: 1)

func fill(_ rect: CGRect, radius: CGFloat = 0, _ color: CGColor) {
    context.setFillColor(color)
    context.addPath(CGPath(roundedRect: rect, cornerWidth: radius, cornerHeight: radius, transform: nil))
    context.fillPath()
}

// 坐标原点在左下角
fill(CGRect(x: 0, y: 0, width: CGFloat(side), height: CGFloat(side)), green)
// 下载箭头：一根竖杆加一个向下的三角尖，下面一道托盘
fill(CGRect(x: 462, y: 560, width: 100, height: 300), radius: 50, white)
context.setFillColor(white)
context.beginPath()
context.move(to: CGPoint(x: 312, y: 640))
context.addLine(to: CGPoint(x: 712, y: 640))
context.addLine(to: CGPoint(x: 512, y: 440))
context.closePath()
context.fillPath()
fill(CGRect(x: 262, y: 300, width: 500, height: 90), radius: 45, white)

guard let image = context.makeImage() else {
    print("couldn't make the image")
    exit(3)
}
let url = URL(fileURLWithPath: CommandLine.arguments[1]) as CFURL
guard let destination = CGImageDestinationCreateWithURL(url, "public.png" as CFString, 1, nil) else {
    print("couldn't create the PNG file")
    exit(4)
}
CGImageDestinationAddImage(destination, image, nil)
guard CGImageDestinationFinalize(destination) else {
    print("couldn't write the PNG file")
    exit(5)
}
