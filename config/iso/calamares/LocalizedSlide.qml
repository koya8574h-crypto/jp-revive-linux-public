import QtQuick 2.0
import calamares.slideshow 1.0

Slide {
    id: slide
    property string message
    readonly property string localized: qsTranslate("InstallSlideshow", message)

    Column {
        width: parent.width * 0.92
        anchors.centerIn: parent
        spacing: Math.min(16, slide.height / 22)

        Image {
            anchors.horizontalCenter: parent.horizontalCenter
            width: Math.min(64, slide.height * 0.18)
            height: width
            source: "mark.png"
            fillMode: Image.PreserveAspectFit
        }
        Text {
            width: parent.width
            text: "JP Revive"
            color: "#6ED9DA"
            horizontalAlignment: Text.AlignHCenter
            font.bold: true
            font.pixelSize: Math.min(30, Math.max(16, slide.height / 10))
        }
        Text {
            width: parent.width
            text: slide.localized
            color: "#F1F5F9"
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            horizontalAlignment: Text.AlignHCenter
            font.pixelSize: Math.min(26, Math.max(15, slide.height / 12))
        }
    }
}
