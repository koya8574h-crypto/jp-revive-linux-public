import QtQuick
import QtQuick.Controls.Basic as Controls

Controls.Pane {
    id: screen
    width: 960
    height: 600
    padding: 0

    readonly property color ink: "#F1F5F9"
    readonly property color muted: "#B7CCD7"
    readonly property color accent: "#6ED9DA"
    background: Rectangle { color: "#102537" }
    palette.window: "#102537"
    palette.windowText: screen.ink
    palette.base: "#0B1C2B"
    palette.text: screen.ink
    palette.button: "#18384A"
    palette.buttonText: screen.ink
    palette.dark: screen.muted
    palette.mid: "#527286"
    palette.highlight: screen.accent
    palette.highlightedText: "#102537"

    Component.onCompleted: {
        if (username.text.length)
            password.forceActiveFocus()
        else
            username.forceActiveFocus()
    }

    function login() {
        if (username.text.length && sessions.currentIndex >= 0) {
            status.text = ""
            sddm.login(username.text, password.text, sessions.currentIndex)
        }
    }

    Connections {
        target: sddm
        function onLoginFailed() {
            password.clear()
            status.text = "ログインできませんでした。ユーザー名とパスワードを確認してください。"
            password.forceActiveFocus()
        }
    }

    Image {
        anchors.fill: parent
        source: config.stringValue("background")
        fillMode: Image.PreserveAspectCrop
    }

    Rectangle {
        width: Math.min(416, parent.width - 40)
        height: form.implicitHeight + 48
        anchors.centerIn: parent
        radius: 16
        color: "#102537"
        border.color: "#2C4D60"

        Column {
            id: form
            anchors.fill: parent
            anchors.margins: 24
            spacing: 9

            Row {
                spacing: 12
                Image { width: 44; height: 44; source: "mark.png" }
                Text {
                    height: 44
                    text: "JP Revive"
                    color: screen.ink
                    verticalAlignment: Text.AlignVCenter
                    font.pixelSize: 25
                    font.bold: true
                }
            }

            Text { text: "ユーザー名"; color: screen.muted; font.pixelSize: 13 }
            Controls.TextField {
                id: username
                objectName: "username"
                width: parent.width
                height: 36
                text: userModel.lastUser
                color: screen.ink
                Accessible.name: "ユーザー名"
                onAccepted: password.forceActiveFocus()
                background: Rectangle {
                    radius: 5
                    color: "#0B1C2B"
                    border.color: username.activeFocus ? screen.accent : "#527286"
                }
            }

            Text { text: "パスワード"; color: screen.muted; font.pixelSize: 13 }
            Controls.TextField {
                id: password
                objectName: "password"
                width: parent.width
                height: 36
                echoMode: TextInput.Password
                color: screen.ink
                Accessible.name: "パスワード"
                onAccepted: screen.login()
                background: Rectangle {
                    radius: 5
                    color: "#0B1C2B"
                    border.color: password.activeFocus ? screen.accent : "#527286"
                }
            }

            Text { text: "セッション"; color: screen.muted; font.pixelSize: 13 }
            Controls.ComboBox {
                id: sessions
                objectName: "sessions"
                width: parent.width
                height: 36
                model: sessionModel
                textRole: "name"
                currentIndex: sessionModel.lastIndex >= 0 ? sessionModel.lastIndex : 0
                Accessible.name: "セッション"
            }

            Controls.Button {
                id: loginButton
                objectName: "login"
                width: parent.width
                height: 36
                text: "ログイン"
                enabled: !!username.text.length && sessions.currentIndex >= 0
                onClicked: screen.login()
                contentItem: Text {
                    text: loginButton.text
                    color: "#102537"
                    opacity: loginButton.enabled ? 1 : 0.65
                    font.bold: true
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
                background: Rectangle {
                    radius: 5
                    color: loginButton.down ? "#43AEBC" : screen.accent
                    border.width: loginButton.activeFocus ? 2 : 0
                    border.color: screen.ink
                    opacity: loginButton.enabled ? 1 : 0.6
                }
            }

            Text {
                id: status
                objectName: "status"
                width: parent.width
                visible: text.length > 0
                wrapMode: Text.Wrap
                color: "#FFB8B8"
                font.pixelSize: 13
            }

            Row {
                spacing: 8
                Controls.ComboBox {
                    model: keyboard.layouts
                    textRole: "shortName"
                    currentIndex: keyboard.currentLayout
                    onActivated: keyboard.currentLayout = currentIndex
                    visible: count > 1
                    Accessible.name: "キーボード配列"
                }
                Controls.Button { text: "再起動"; enabled: sddm.canReboot; onClicked: sddm.reboot() }
                Controls.Button { text: "電源を切る"; enabled: sddm.canPowerOff; onClicked: sddm.powerOff() }
            }
        }
    }
}
