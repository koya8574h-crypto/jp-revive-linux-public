import QtQuick 2.0
import calamares.slideshow 1.0

Presentation {
    id: presentation

    Rectangle { anchors.fill: parent; z: -1; color: "#102537" }

    Timer {
        interval: 15000
        running: true
        repeat: true
        onTriggered: presentation.goToNextSlide()
    }

    LocalizedSlide {
        message: QT_TRANSLATE_NOOP("InstallSlideshow", "JP Revive uses few resources for everyday tasks.")
    }

    LocalizedSlide {
        message: QT_TRANSLATE_NOOP("InstallSlideshow", "Applications for everyday tasks")
    }

    LocalizedSlide {
        message: QT_TRANSLATE_NOOP("InstallSlideshow", "Find more applications in Discover.")
    }

    LocalizedSlide {
        message: QT_TRANSLATE_NOOP("InstallSlideshow", "Customize your LXQt desktop.")
    }

    LocalizedSlide {
        message: QT_TRANSLATE_NOOP("InstallSlideshow", "Open the desktop manual for help with LXQt.")
    }

    LocalizedSlide {
        message: QT_TRANSLATE_NOOP("InstallSlideshow", "Please wait while installation finishes.")
    }
}
