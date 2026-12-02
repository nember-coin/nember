// Copyright (c) 2011-2016 The Bitcoin Core developers
// Copyright (c) 2017-2021 The Raven Core developers
// Copyright (c) 2026 Nember developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#ifndef RAVEN_QT_GUICONSTANTS_H
#define RAVEN_QT_GUICONSTANTS_H

/* Milliseconds between model updates */
static const int MODEL_UPDATE_DELAY = 250;

/* AskPassphraseDialog -- Maximum passphrase length */
static const int MAX_PASSPHRASE_SIZE = 1024;

/* RavenGUI -- Size of icons in status bar */
static const int STATUSBAR_ICONSIZE = 16;

static const bool DEFAULT_SPLASHSCREEN = true;

/* Invalid field background style */
// Nember: a red border and a light red tint; padding and corners come from
// the app style sheet, so a field keeps its shape when it turns red.
#define STYLE_INVALID "border: 1px solid #e5484d; background-color: rgba(229,72,77,0.14);"
#define STYLE_VALID ""

/* Transaction list -- unconfirmed transaction */
#define COLOR_UNCONFIRMED QColor(128, 128, 128)
/* Transaction list -- negative amount */
#define COLOR_NEGATIVE QColor(229, 72, 77)
/* Transaction list -- bare address (without label) */
#define COLOR_BAREADDRESS QColor(140, 140, 140)
/* Transaction list -- TX status decoration - open until date */
#define COLOR_TX_STATUS_OPENUNTILDATE QColor(64, 64, 255)
/* Transaction list -- TX status decoration - danger, tx needs attention */
#define COLOR_TX_STATUS_DANGER QColor(200, 100, 100)
/* Transaction list -- TX status decoration - default color */
#define COLOR_BLACK QColor(0, 0, 0)
/* Widget Background color - default color */
#define COLOR_WHITE QColor(255, 255, 255)

#define COLOR_WALLETFRAME_SHADOW QColor(0,0,0,71)

/* Nember fonts, loaded from resources in RavenGUI::loadFonts() */
#define FONT_BODY "Inter"
#define FONT_HEADING "Space Grotesk"

/* Color of labels (Nember: warm grey, readable on light and dark) */
#define COLOR_LABELS QColor("#6e6a64")

/** LIGHT MODE */
/* Background color, very light warm gray */
#define COLOR_BACKGROUND_LIGHT QColor("#f6f4f0")
/* Nember glow orange */
#define COLOR_DARK_ORANGE QColor("#ff6a2b")
/* Nember amber */
#define COLOR_LIGHT_ORANGE QColor("#f5a524")
/* Nember coal (side bar gradient bottom; name kept from upstream) */
#define COLOR_DARK_BLUE QColor("#14161a")
/* Nember slate (side bar gradient top; name kept from upstream) */
#define COLOR_LIGHT_BLUE QColor("#2a2e35")
/* Asset text */
#define COLOR_ASSET_TEXT QColor(255, 255, 255)
/* Shadow color - light mode */
#define COLOR_SHADOW_LIGHT QColor("#e4e0d9")
/* Toolbar not selected text color */
#define COLOR_TOOLBAR_NOT_SELECTED_TEXT QColor("#b9b5ae")
/* Toolbar selected text color */
#define COLOR_TOOLBAR_SELECTED_TEXT COLOR_WHITE
/* Send entries background color */
#define COLOR_SENDENTRIES_BACKGROUND QColor("#f6f4f0")


/** DARK MODE */
/* Widget background color, dark mode */
#define COLOR_WIDGET_BACKGROUND_DARK QColor("#1f2228")
/* Shadow color - dark mode */
#define COLOR_SHADOW_DARK QColor("#0c0e11")
/* Side bar gradient top - dark mode (slate) */
#define COLOR_LIGHT_BLUE_DARK QColor("#2a2e35")
/* Side bar gradient bottom - dark mode */
#define COLOR_DARK_BLUE_DARK QColor("#0c0e11")
/* Pricing widget background color */
#define COLOR_PRICING_WIDGET QColor("#1a1c21")
/* Main background - dark mode (Nember coal) */
#define COLOR_BACKGROUND_DARK QColor("#14161a")
/* Dark mode administrator asset background color */
#define COLOR_ADMIN_CARD_DARK COLOR_BLACK
/* Dark mode regular asset background color */
#define COLOR_REGULAR_CARD_DARK_BLUE_DARK_MODE QColor("#101215")
/* Dark mode regular asset background color */
#define COLOR_REGULAR_CARD_LIGHT_BLUE_DARK_MODE QColor("#1f2228")
/* Toolbar not selected text color */
#define COLOR_TOOLBAR_NOT_SELECTED_TEXT_DARK_MODE QColor("#8a867f")
/* Toolbar selected text color */
#define COLOR_TOOLBAR_SELECTED_TEXT_DARK_MODE QColor("#f2efea")
/* Send entries background color dark mode */
#define COLOR_SENDENTRIES_BACKGROUND_DARK QColor("#1f2228")


/* Label color as a string (same as COLOR_LABELS) */
#define STRING_LABEL_COLOR "color: #6e6a64"
#define STRING_LABEL_COLOR_WARNING "color: #FF8080"








/* Tooltips longer than this (in characters) are converted into rich text,
   so that they can be word-wrapped.
 */
static const int TOOLTIP_WRAP_THRESHOLD = 80;

/* Maximum allowed URI length */
static const int MAX_URI_LENGTH = 255;

/* QRCodeDialog -- size of exported QR Code image */
#define QR_IMAGE_SIZE 300

/* Number of frames in spinner animation */
#define SPINNER_FRAMES 36

#define QAPP_ORG_NAME "Nember"
#define QAPP_ORG_DOMAIN "nember.invalid"
#define QAPP_APP_NAME_DEFAULT "Nember-Qt"
#define QAPP_APP_NAME_TESTNET "Nember-Qt-testnet"

/* Default third party browser urls.
 * Nember: none by default. The upstream list pointed at Ravencoin block
 * explorers, which show a different chain. Users can add their own Nember
 * explorer, for example http://<node>:16365/tx/%s, in the options dialog. */
#define DEFAULT_THIRD_PARTY_BROWSERS ""

/* Default IPFS viewer */
#define DEFAULT_IPFS_VIEWER "https://ipfs.io/ipfs/%s"

#endif // RAVEN_QT_GUICONSTANTS_H
