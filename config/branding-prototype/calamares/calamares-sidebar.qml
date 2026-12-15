import QtQuick 2.15
import io.calamares.ui 1.0
import io.calamares.core 1.0

// Keep the full window width available for the 780px time zone map.
Rectangle {
    id: panel
    height: 30
    color: Branding.styleString(Branding.SidebarBackground)
    readonly property color ink: Branding.styleString(Branding.SidebarText)
    readonly property color accent: Branding.styleString(Branding.SidebarBackgroundCurrent)

    Text {
        id: product
        anchors.left: parent.left
        anchors.leftMargin: 12
        anchors.verticalCenter: parent.verticalCenter
        text: "JP Revive"
        color: panel.accent
        font.bold: true
    }

    Repeater {
        id: steps
        model: ViewManager
        Text {
            visible: index === ViewManager.currentStepIndex
            anchors.left: product.right
            anchors.leftMargin: 18
            anchors.right: tools.left
            anchors.rightMargin: 12
            anchors.verticalCenter: parent.verticalCenter
            text: (index + 1) + " / " + steps.count + "    " + display
            textFormat: Text.PlainText
            color: panel.ink
            elide: Text.ElideRight
        }
    }

    Row {
        id: tools
        anchors.right: parent.right
        anchors.rightMargin: 12
        anchors.verticalCenter: parent.verticalCenter
        spacing: 14
        visible: typeof debug !== "undefined" && debug !== null

        Text {
            text: qsTr("About")
            color: panel.ink
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: debug.about()
            }
        }
        Text {
            visible: tools.visible && debug.enabled
            text: qsTr("Debug")
            color: panel.ink
            MouseArea {
                anchors.fill: parent
                cursorShape: Qt.PointingHandCursor
                onClicked: debug.toggle()
            }
        }
    }

    Rectangle {
        anchors.bottom: parent.bottom
        height: 2
        width: steps.count ? parent.width * (ViewManager.currentStepIndex + 1) / steps.count : 0
        color: panel.accent
    }
}
