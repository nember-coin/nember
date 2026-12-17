// Copyright (c) 2011-2016 The Bitcoin Core developers
// Copyright (c) 2017-2021 The Raven Core developers
// Copyright (c) 2026 Nember developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#include "overviewpage.h"
#include "ui_overviewpage.h"

#include "ravenunits.h"
#include "clientmodel.h"
#include "guiconstants.h"
#include "guiutil.h"
#include "optionsmodel.h"
#include "platformstyle.h"
#include "transactionfilterproxy.h"
#include "transactiontablemodel.h"
#include "assetfilterproxy.h"
#include "assettablemodel.h"
#include "walletmodel.h"
#include "chainparams.h"
#include "assetrecord.h"
#include "transactionrecord.h"

#include <QAbstractItemDelegate>
#include <QFrame>
#include <QGridLayout>
#include <QHBoxLayout>
#include <QVBoxLayout>
#include <QLabel>
#include <QDateTime>
#include <QPainter>
#include <QDesktopServices>
#include <QMouseEvent>
#include <validation.h>
#include <utiltime.h>

#include <algorithm>

#define DECORATION_SIZE 44
#define NUM_ITEMS 6
#define BLOCK_CHART_SIZE 30

#include <QDebug>
#include <QTimer>
#include <QPainterPath>
#include <QGraphicsDropShadowEffect>
#include <QScrollBar>
#include <QUrl>

#if QT_VERSION < QT_VERSION_CHECK(5, 11, 0)
#define QTversionPreFiveEleven
#endif

class TxViewDelegate : public QAbstractItemDelegate
{
    Q_OBJECT
public:
    explicit TxViewDelegate(const PlatformStyle *_platformStyle, QObject *parent=nullptr):
        QAbstractItemDelegate(parent), unit(RavenUnits::RVN),
        platformStyle(_platformStyle)
    {

    }

    inline void paint(QPainter *painter, const QStyleOptionViewItem &option,
                      const QModelIndex &index ) const
    {
        // Nember: one row per transaction, columns lined up like a table:
        // icon, kind (Mined / Received / Sent), address and time, amount.
        painter->save();
        painter->setRenderHint(QPainter::Antialiasing, true);

        const QRect row = option.rect;
        const QColor text = platformStyle->TextColor();
        const QColor caption = darkModeEnabled ? QColor("#8a867f") : COLOR_LABELS;
        const QColor ember = darkModeEnabled ? COLOR_LIGHT_ORANGE : QColor("#b5600c");

        const int type = index.data(TransactionTableModel::TypeRole).toInt();
        const bool mined = type == TransactionRecord::Generated;
        const bool confirmed = index.data(TransactionTableModel::ConfirmedRole).toBool();
        const qint64 amount = index.data(TransactionTableModel::AmountRole).toLongLong();
        const QDateTime date = index.data(TransactionTableModel::DateRole).toDateTime();
        QString address = index.data(Qt::DisplayRole).toString();

        QString kind;
        switch (type) {
        case TransactionRecord::Generated: kind = tr("Mined"); break;
        case TransactionRecord::RecvWithAddress:
        case TransactionRecord::RecvFromOther: kind = tr("Received"); break;
        case TransactionRecord::SendToAddress:
        case TransactionRecord::SendToOther: kind = tr("Sent"); break;
        case TransactionRecord::SendToSelf: kind = tr("To yourself"); break;
        default: kind = amount >= 0 ? tr("Received") : tr("Sent"); break;
        }

        // Mined coins glow, incoming is plain text, outgoing is muted.
        QColor accent = mined ? ember : (amount >= 0 ? text : caption);
        if (!confirmed) accent = COLOR_UNCONFIRMED;

        // Thin line between rows (not above the first one).
        if (index.row() > 0) {
            QColor sep = text;
            sep.setAlpha(darkModeEnabled ? 22 : 30);
            painter->setPen(sep);
            painter->drawLine(row.left(), row.top(), row.right(), row.top());
        }

        const int iconSize = 18;
        QIcon icon = qvariant_cast<QIcon>(index.data(TransactionTableModel::RawDecorationRole));
        icon = platformStyle->SingleColorIcon(icon, accent);
        icon.paint(painter, QRect(row.left() + 2, row.center().y() - iconSize / 2, iconSize, iconSize));

        const int kindLeft = row.left() + 34;
        const int kindWidth = 110;
        const int amountWidth = 150;
        const QRect kindRect(kindLeft, row.top(), kindWidth, row.height());
        const QRect amountRect(row.right() - amountWidth, row.top(), amountWidth, row.height());
        const QRect infoRect(kindLeft + kindWidth + 8, row.top(), amountRect.left() - kindLeft - kindWidth - 24, row.height());

        QFont body = painter->font();
#if !defined(Q_OS_MAC)
        body.setFamily(FONT_BODY);
#endif
        body.setPixelSize(13);
        painter->setFont(body);
        painter->setPen(text);
        painter->drawText(kindRect, Qt::AlignLeft | Qt::AlignVCenter, kind);

        QFont small = body;
        small.setPixelSize(12);
        painter->setFont(small);
        painter->setPen(caption);
        QString info = address.isEmpty() ? GUIUtil::dateTimeStr(date) : address + QString(" ") + QChar(0x00B7) + QString(" ") + GUIUtil::dateTimeStr(date);
        info = painter->fontMetrics().elidedText(info, Qt::ElideMiddle, infoRect.width());
        painter->drawText(infoRect, Qt::AlignLeft | Qt::AlignVCenter, info);

        if (index.data(TransactionTableModel::WatchonlyRole).toBool()) {
            QIcon iconWatchonly = qvariant_cast<QIcon>(index.data(TransactionTableModel::WatchonlyDecorationRole));
            iconWatchonly.paint(painter, QRect(amountRect.left() - 20, row.center().y() - 8, 16, 16));
        }

        QString amountText = RavenUnits::format(unit, amount, true, RavenUnits::separatorAlways);
        if (!confirmed) amountText = QString("[") + amountText + QString("]");
        painter->setFont(GUIUtil::nemberMonoFont(13));
        painter->setPen(accent);
        painter->drawText(amountRect, Qt::AlignRight | Qt::AlignVCenter, amountText);

        painter->restore();
    }

    inline QSize sizeHint(const QStyleOptionViewItem &option, const QModelIndex &index) const
    {
        return QSize(DECORATION_SIZE, DECORATION_SIZE);
    }

    int unit;
    const PlatformStyle *platformStyle;

};

class AssetViewDelegate : public QAbstractItemDelegate
{
Q_OBJECT
public:
    explicit AssetViewDelegate(const PlatformStyle *_platformStyle, QObject *parent=nullptr):
            QAbstractItemDelegate(parent), unit(RavenUnits::RVN),
            platformStyle(_platformStyle)
    {

    }

    inline void paint(QPainter *painter, const QStyleOptionViewItem &option,
                      const QModelIndex &index ) const
    {
        painter->save();

        /** Get the icon for the administrator of the asset */
        QPixmap pixmap = qvariant_cast<QPixmap>(index.data(Qt::DecorationRole));
        QPixmap ipfspixmap = qvariant_cast<QPixmap>(index.data(AssetTableModel::AssetIPFSHashDecorationRole));

        bool admin = index.data(AssetTableModel::AdministratorRole).toBool();

        /** Need to know the heigh to the pixmap. If it is 0 we don't we dont own this asset so dont have room for the icon */
        int nIconSize = admin ? pixmap.height() : 0;
        int nIPFSIconSize = ipfspixmap.height();
        int extraNameSpacing = 12;
        if (nIconSize)
            extraNameSpacing = 0;

        /** Get basic padding and half height */
        QRect mainRect = option.rect;
        int xspace = nIconSize + 32;
        int ypad = 2;

        // Create the gradient rect to draw the gradient over
        QRect gradientRect = mainRect;
        gradientRect.setTop(gradientRect.top() + 2);
        gradientRect.setBottom(gradientRect.bottom() - 2);
        gradientRect.setRight(gradientRect.right() - 20);

        int halfheight = (gradientRect.height() - 2*ypad)/2;

        /** Create the three main rectangles  (Icon, Name, Amount) */
        QRect assetAdministratorRect(QPoint(20, gradientRect.top() + halfheight/2 - 3*ypad), QSize(nIconSize, nIconSize));
        QRect assetNameRect(gradientRect.left() + xspace - extraNameSpacing, gradientRect.top()+ypad+(halfheight/2), gradientRect.width() - xspace, halfheight + ypad);
        QRect amountRect(gradientRect.left() + xspace, gradientRect.top()+ypad+(halfheight/2), gradientRect.width() - xspace - 24, halfheight);
        QRect ipfsLinkRect(QPoint(gradientRect.right() - nIconSize/2, gradientRect.top() + halfheight/1.5), QSize(nIconSize/2, nIconSize/2));

        // Create the gradient for the asset items
        QLinearGradient gradient(mainRect.topLeft(), mainRect.bottomRight());

        // Select the color of the gradient
        if (admin) {
            if (darkModeEnabled) {
                gradient.setColorAt(0, COLOR_ADMIN_CARD_DARK);
                gradient.setColorAt(1, COLOR_ADMIN_CARD_DARK);
            } else {
                gradient.setColorAt(0, COLOR_DARK_ORANGE);
                gradient.setColorAt(1, COLOR_LIGHT_ORANGE);
            }
        } else {
            if (darkModeEnabled) {
                gradient.setColorAt(0, COLOR_REGULAR_CARD_LIGHT_BLUE_DARK_MODE);
                gradient.setColorAt(1, COLOR_REGULAR_CARD_DARK_BLUE_DARK_MODE);
            } else {
                gradient.setColorAt(0, COLOR_LIGHT_BLUE);
                gradient.setColorAt(1, COLOR_DARK_BLUE);
            }
        }

        // Using 4 are the radius because the pixels are solid
        QPainterPath path;
        path.addRoundedRect(gradientRect, 4, 4);

        // Paint the gradient
        painter->setRenderHint(QPainter::Antialiasing);
        painter->fillPath(path, gradient);

        /** Draw asset administrator icon */
        if (nIconSize)
            painter->drawPixmap(assetAdministratorRect, pixmap);

        if (nIPFSIconSize)
            painter->drawPixmap(ipfsLinkRect, ipfspixmap);

        /** Create the font that is used for painting the asset name */
        QFont nameFont;
#if !defined(Q_OS_MAC)
        nameFont.setFamily(FONT_BODY);
#endif
        nameFont.setPixelSize(18);
        nameFont.setWeight(QFont::Weight::Normal);
        nameFont.setLetterSpacing(QFont::SpacingType::AbsoluteSpacing, -0.4);

        /** Create the font that is used for painting the asset amount */
        QFont amountFont;
#if !defined(Q_OS_MAC)
        amountFont.setFamily(FONT_BODY);
#endif
        amountFont.setPixelSize(14);
        amountFont.setWeight(QFont::Weight::Normal);
        amountFont.setLetterSpacing(QFont::SpacingType::AbsoluteSpacing, -0.3);

        /** Get the name and formatted amount from the data */
        QString name = index.data(AssetTableModel::AssetNameRole).toString();
        QString amountText = index.data(AssetTableModel::FormattedAmountRole).toString();

        // Setup the pens
        QColor textColor = COLOR_WHITE;
        if (darkModeEnabled)
            textColor = COLOR_TOOLBAR_SELECTED_TEXT_DARK_MODE;

        QPen penName(textColor);

        /** Start Concatenation of Asset Name */
        // Get the width in pixels that the amount takes up (because they are different font,
        // we need to do this before we call the concatenate function
        painter->setFont(amountFont);
        #ifndef QTversionPreFiveEleven
        	int amount_width = painter->fontMetrics().horizontalAdvance(amountText);
		#else
			int amount_width = painter->fontMetrics().width(amountText);
		#endif
        // Set the painter for the font used for the asset name, so that the concatenate function estimated width correctly
        painter->setFont(nameFont);

        GUIUtil::concatenate(painter, name, amount_width, assetNameRect.left(), amountRect.right());

        /** Paint the asset name */
        painter->setPen(penName);
        painter->drawText(assetNameRect, Qt::AlignLeft|Qt::AlignVCenter, name);

        /** Paint the amount */
        painter->setFont(amountFont);
        painter->drawText(amountRect, Qt::AlignRight|Qt::AlignVCenter, amountText);

        painter->restore();
    }

    inline QSize sizeHint(const QStyleOptionViewItem &option, const QModelIndex &index) const
    {
        return QSize(42, 42);
    }

    int unit;
    const PlatformStyle *platformStyle;

};
/** Nember: blend from amber (#f5a524) to ember orange (#ff6a2b), t in 0..1. */
static QColor emberBlend(double t)
{
    const QColor a("#f5a524"), b("#ff6a2b");
    return QColor(a.red() + (b.red() - a.red()) * t,
                  a.green() + (b.green() - a.green()) * t,
                  a.blue() + (b.blue() - a.blue()) * t);
}

/** Nember: cooling fins on the balance card, rising and warming from amber
    to orange like the ribs of the logo. Decoration only. */
class EmberFins : public QWidget
{
public:
    explicit EmberFins(QWidget *parent) : QWidget(parent)
    {
        setFixedWidth(260);
        setSizePolicy(QSizePolicy::Fixed, QSizePolicy::Expanding);
        setAttribute(Qt::WA_TransparentForMouseEvents);
        // Plain QWidget subclass: keep the main window's ".QWidget" background off it.
        setStyleSheet("background: transparent;");
    }

protected:
    void paintEvent(QPaintEvent *) override
    {
        QPainter p(this);
        const int fins = 10, gap = 6, right = 24, top = 14;
        const double w = (width() - right - gap * (fins - 1)) / double(fins);
        if (w < 2) return;
        for (int i = 0; i < fins; ++i) {
            const double t = i / double(fins - 1);
            const int h = int((height() - top) * (0.22 + 0.72 * t));
            QColor c = emberBlend(t);
            c.setAlphaF(darkModeEnabled ? 0.18 + 0.37 * t : 0.22 + 0.45 * t);
            p.fillRect(QRectF(i * (w + gap), height() - h, w, h), c);
        }
    }
};

/** Nember: time between the last blocks as a row of fins. Older blocks are
    grey, the newest ten glow; the dashed line is the 60 s target. */
class BlockTimeChart : public QWidget
{
public:
    explicit BlockTimeChart(QWidget *parent) : QWidget(parent)
    {
        setMinimumHeight(52);
        setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Fixed);
        setStyleSheet("background: transparent;");
    }

    void setTimes(const std::vector<int> &secs)
    {
        times = secs;
        update();
    }


protected:
    void paintEvent(QPaintEvent *) override
    {
        QPainter p(this);
        p.setRenderHint(QPainter::Antialiasing, false);
        const int n = std::max<int>(times.size(), 1);
        const int gap = 4;
        const double w = (width() - gap * (n - 1)) / double(n);
        const double scale = 180.0; // a 3-minute block reaches the top
        const int base = height() - 1;
        const QColor grey = darkModeEnabled ? QColor("#4a4d54") : QColor("#d3cec6");
        const int glowing = 10;
        for (int i = 0; i < (int)times.size(); ++i) {
            const double v = std::min(1.0, std::max(0, times[i]) / scale);
            const int h = std::max(2, int(v * (height() - 2)));
            const int fromEnd = times.size() - 1 - i;
            QColor c = fromEnd < glowing ? emberBlend(1.0 - fromEnd / double(glowing - 1)) : grey;
            p.fillRect(QRectF(i * (w + gap), base - h + 1, w, h), c);
        }
        // 60-second target line.
        QPen pen(darkModeEnabled ? QColor("#8a867f") : COLOR_LABELS);
        pen.setStyle(Qt::DashLine);
        p.setPen(pen);
        const int y = base - int(60.0 / scale * (height() - 2));
        p.drawLine(0, y, width(), y);
    }

private:
    std::vector<int> times;
};

#include "overviewpage.moc"
#include "ravengui.h"
#include <QFontDatabase>

OverviewPage::OverviewPage(const PlatformStyle *platformStyle, QWidget *parent) :
    QWidget(parent),
    ui(new Ui::OverviewPage),
    clientModel(0),
    walletModel(0),
    currentBalance(-1),
    currentUnconfirmedBalance(-1),
    currentImmatureBalance(-1),
    currentWatchOnlyBalance(-1),
    currentWatchUnconfBalance(-1),
    currentWatchImmatureBalance(-1),
    txdelegate(new TxViewDelegate(platformStyle, this)),
    assetdelegate(new AssetViewDelegate(platformStyle, this))
{
    ui->setupUi(this);

    // use a SingleColorIcon for the "out of sync warning" icon
    QIcon icon = platformStyle->SingleColorIcon(":/icons/warning");
    icon.addPixmap(icon.pixmap(QSize(64,64), QIcon::Normal), QIcon::Disabled); // also set the disabled icon because we are using a disabled QPushButton to work around missing HiDPI support of QLabel (https://bugreports.qt.io/browse/QTBUG-42503)
    ui->labelTransactionsStatus->setIcon(icon);
    ui->labelWalletStatus->setIcon(icon);
    ui->labelAssetStatus->setIcon(icon);

    // Recent transactions
    ui->listTransactions->setItemDelegate(txdelegate);
    ui->listTransactions->setIconSize(QSize(DECORATION_SIZE, DECORATION_SIZE));
    ui->listTransactions->setMinimumHeight(3 * (DECORATION_SIZE + 2)); // grows with the window
    ui->listTransactions->setAttribute(Qt::WA_MacShowFocusRect, false);

    /** Create the list of assets */
    ui->listAssets->setItemDelegate(assetdelegate);
    ui->listAssets->setIconSize(QSize(42, 42));
    ui->listAssets->setMinimumHeight(5 * (42 + 2));
    ui->listAssets->viewport()->setAutoFillBackground(false);

    // Delay before filtering assetes in ms
    static const int input_filter_delay = 200;

    QTimer *asset_typing_delay;
    asset_typing_delay = new QTimer(this);
    asset_typing_delay->setSingleShot(true);
    asset_typing_delay->setInterval(input_filter_delay);
    connect(ui->assetSearch, SIGNAL(textChanged(QString)), asset_typing_delay, SLOT(start()));
    connect(asset_typing_delay, SIGNAL(timeout()), this, SLOT(assetSearchChanged()));

    connect(ui->listTransactions, SIGNAL(clicked(QModelIndex)), this, SLOT(handleTransactionClicked(QModelIndex)));
    ui->listAssets->viewport()->installEventFilter(this);

    // start with displaying the "out of sync" warnings
    showOutOfSyncWarning(true);
    connect(ui->labelWalletStatus, SIGNAL(clicked()), this, SLOT(handleOutOfSyncWarningClicks()));
    connect(ui->labelAssetStatus, SIGNAL(clicked()), this, SLOT(handleOutOfSyncWarningClicks()));
    connect(ui->labelTransactionsStatus, SIGNAL(clicked()), this, SLOT(handleOutOfSyncWarningClicks()));

    // Nember: one card style for the whole page, numbers in monospace, the
    // balance large, ember orange only where it means something.
    const bool dark = darkModeEnabled;
    const QString card = dark ? "#1c1f24" : "#ffffff";
    const QString border = dark ? "#2a2e35" : "#e2ddd5";
    const QString strongBorder = dark ? "#3a3e46" : "#cfc9bf";
    const QString text = dark ? "#f2efea" : "#14161a";
    const QString caption = dark ? "#8a867f" : "#6e6a64";
    const QString unitColor = dark ? "#f5a524" : "#b5600c";
#if defined(Q_OS_MAC)
    const QString mono = "Menlo";
#else
    const QString mono = "Consolas, \"DejaVu Sans Mono\", monospace";
#endif
    setStyleSheet(QString(
        "#frame, #frame_2, #chartFrame, #assetFrame, QFrame[nemberTile=\"true\"] { background-color: %1; border: 1px solid %2; border-radius: 12px; }"
        "QLabel[nemberCaption=\"true\"] { color: %5; font-family: Inter; font-size: 12px; background: transparent; border: none; }"
        "#labelBalance { color: %4; font-family: %6; font-size: 34px; }"
        "#labelTotal { color: %5; font-family: %6; font-size: 13px; }"
        "#labelUnconfirmed, #labelImmature { color: %4; font-family: %6; font-size: 16px; }"
        "#netList { background: transparent; border: none; border-left: 1px solid %2; }"
        "QLabel[nemberNetValue=\"true\"] { color: %4; font-family: %6; font-size: 13px; background: transparent; border: none; }"
        "#labelNetStatus { color: %5; font-size: 12px; background: transparent; border: none; }"
        "#labelWatchAvailable, #labelWatchPending, #labelWatchImmature, #labelWatchTotal { color: %5; font-family: %6; font-size: 12px; }"
        "#recentTransactionsLabel { color: %4; font-family: \"Space Grotesk\"; font-size: 15px; }"
        "QPushButton#overviewSendButton { background-color: #ff6a2b; border: 1px solid #ff6a2b; color: #14161a; border-radius: 8px; padding: 8px 24px; font-weight: 600; }"
        "QPushButton#overviewSendButton:hover { background-color: #ff8148; border-color: #ff8148; }"
        "QPushButton#overviewReceiveButton { background-color: transparent; border: 1px solid %3; color: %4; border-radius: 8px; padding: 8px 24px; }"
        "QPushButton#overviewReceiveButton:hover { border-color: #ff6a2b; }"
    ).arg(card, border, strongBorder, text, caption, mono));
    balanceUnitColor = unitColor;

    ui->labelBalance->setTextFormat(Qt::RichText);
    ui->pageLayout->setStretchFactor(ui->frame_2, 1);

    // Cooling fins on the right of the balance card.
    ui->heroLayout->setStretch(0, 1);
    ui->heroLayout->addWidget(new EmberFins(ui->frame));

    connect(ui->overviewSendButton, &QPushButton::clicked, this, &OverviewPage::sendCoinsClicked);
    connect(ui->overviewReceiveButton, &QPushButton::clicked, this, &OverviewPage::receiveCoinsClicked);

    createNetworkCard();

    /** Create the search bar for assets */
    ui->assetSearch->setAttribute(Qt::WA_MacShowFocusRect, 0);
    ui->assetSearch->setStyleSheet(QString(".QLineEdit {border: 1px solid %1; border-radius: 5px;}").arg(COLOR_LABELS.name()));
    ui->assetSearch->setAlignment(Qt::AlignVCenter);
    QFont font = ui->assetSearch->font();
    font.setPointSize(12);
    ui->assetSearch->setFont(font);

    QFontMetrics fm = QFontMetrics(ui->assetSearch->font());
    ui->assetSearch->setFixedHeight(fm.height()+ 5);

    // Trigger the call to show the assets table if assets are active
    showAssets();

    // context menu actions
    sendAction = new QAction(tr("Send Asset"), this);
    QAction *copyAmountAction = new QAction(tr("Copy Amount"), this);
    QAction *copyNameAction = new QAction(tr("Copy Name"), this);
    copyHashAction = new QAction(tr("Copy Hash"), this);
    issueSub = new QAction(tr("Issue Sub Asset"), this);
    issueUnique = new QAction(tr("Issue Unique Asset"), this);
    reissue = new QAction(tr("Reissue Asset"), this);
    openURL = new QAction(tr("Open IPFS in Browser"), this);

    sendAction->setObjectName("Send");
    issueSub->setObjectName("Sub");
    issueUnique->setObjectName("Unique");
    reissue->setObjectName("Reissue");
    copyNameAction->setObjectName("Copy Name");
    copyAmountAction->setObjectName("Copy Amount");
    copyHashAction->setObjectName("Copy Hash");
    openURL->setObjectName("Browse");

    // context menu
    contextMenu = new QMenu(this);
    contextMenu->addAction(sendAction);
    contextMenu->addAction(issueSub);
    contextMenu->addAction(issueUnique);
    contextMenu->addAction(reissue);
    contextMenu->addSeparator();
    contextMenu->addAction(openURL);
    contextMenu->addAction(copyHashAction);
    contextMenu->addSeparator();
    contextMenu->addAction(copyNameAction);
    contextMenu->addAction(copyAmountAction);
    // context menu signals
}

bool OverviewPage::eventFilter(QObject *object, QEvent *event)
{
    // If the asset viewport is being clicked
    if (object == ui->listAssets->viewport() && event->type() == QEvent::MouseButtonPress) {

        // Grab the mouse event
        QMouseEvent * mouseEv = static_cast<QMouseEvent*>(event);

        // Select the current index at the mouse location
        QModelIndex currentIndex = ui->listAssets->indexAt(mouseEv->pos());

        // Open the menu on right click, direct url on left click
        if (mouseEv->buttons() & Qt::RightButton ) {
            handleAssetRightClicked(currentIndex);
        } else if (mouseEv->buttons() & Qt::LeftButton) {
            openIPFSForAsset(currentIndex);
        }
    }

    return QWidget::eventFilter(object, event);
}

void OverviewPage::handleTransactionClicked(const QModelIndex &index)
{
    if(filter)
        Q_EMIT transactionClicked(filter->mapToSource(index));
}

void OverviewPage::handleAssetRightClicked(const QModelIndex &index)
{
    if(assetFilter) {
        // Grab the data elements from the index that we need to disable and enable menu items
        QString name = index.data(AssetTableModel::AssetNameRole).toString();
        QString ipfshash = index.data(AssetTableModel::AssetIPFSHashRole).toString();
        QString ipfsbrowser = walletModel->getOptionsModel()->getIpfsUrl();

        if (IsAssetNameAnOwner(name.toStdString())) {
            name = name.left(name.size() - 1);
            sendAction->setDisabled(true);
        } else {
            sendAction->setDisabled(false);
        }

        // If the ipfs hash isn't there or doesn't start with Qm, disable the action item
        if (ipfshash.count() > 0 && ipfshash.indexOf("Qm") == 0 && ipfsbrowser.indexOf("http") == 0 ) {
            openURL->setDisabled(false);
        } else {
            openURL->setDisabled(true);
        }

        if (ipfshash.count() > 0) {
            copyHashAction->setDisabled(false);
        } else {
            copyHashAction->setDisabled(true);
        }

        if (!index.data(AssetTableModel::AdministratorRole).toBool()) {
            issueSub->setDisabled(true);
            issueUnique->setDisabled(true);
            reissue->setDisabled(true);
        } else {
            issueSub->setDisabled(false);
            issueUnique->setDisabled(false);
            reissue->setDisabled(true);
            CNewAsset asset;
            auto currentActiveAssetCache = GetCurrentAssetCache();
            if (currentActiveAssetCache && currentActiveAssetCache->GetAssetMetaDataIfExists(name.toStdString(), asset))
                if (asset.nReissuable)
                    reissue->setDisabled(false);

        }

        QAction* action = contextMenu->exec(QCursor::pos());

        if (action) {
            if (action->objectName() == "Send")
                Q_EMIT assetSendClicked(assetFilter->mapToSource(index));
            else if (action->objectName() == "Sub")
                Q_EMIT assetIssueSubClicked(assetFilter->mapToSource(index));
            else if (action->objectName() == "Unique")
                Q_EMIT assetIssueUniqueClicked(assetFilter->mapToSource(index));
            else if (action->objectName() == "Reissue")
                Q_EMIT assetReissueClicked(assetFilter->mapToSource(index));
            else if (action->objectName() == "Copy Name")
                GUIUtil::setClipboard(index.data(AssetTableModel::AssetNameRole).toString());
            else if (action->objectName() == "Copy Amount")
                GUIUtil::setClipboard(index.data(AssetTableModel::FormattedAmountRole).toString());
            else if (action->objectName() == "Copy Hash")
                GUIUtil::setClipboard(ipfshash);
            else if (action->objectName() == "Browse") {
                QDesktopServices::openUrl(QUrl::fromUserInput(ipfsbrowser.replace("%s", ipfshash)));
            }
        }
    }
}

void OverviewPage::handleOutOfSyncWarningClicks()
{
    Q_EMIT outOfSyncWarningClicked();
}

OverviewPage::~OverviewPage()
{
    delete ui;
}

void OverviewPage::setBalance(const CAmount& balance, const CAmount& unconfirmedBalance, const CAmount& immatureBalance, const CAmount& watchOnlyBalance, const CAmount& watchUnconfBalance, const CAmount& watchImmatureBalance)
{
    int unit = walletModel->getOptionsModel()->getDisplayUnit();
    currentBalance = balance;
    currentUnconfirmedBalance = unconfirmedBalance;
    currentImmatureBalance = immatureBalance;
    currentWatchOnlyBalance = watchOnlyBalance;
    currentWatchUnconfBalance = watchUnconfBalance;
    currentWatchImmatureBalance = watchImmatureBalance;
    // Nember: big balance without trailing zeros (at least two decimals),
    // the unit small in amber next to it. Exact value, only zeros removed.
    QString big = RavenUnits::format(unit, balance, false, RavenUnits::separatorAlways);
    const int dot = big.indexOf('.');
    if (dot >= 0) {
        while (big.endsWith('0') && big.length() - dot - 1 > 2) big.chop(1);
    }
    ui->labelBalance->setText(QString("%1<span style='font-size:16px; color:%2;'>&nbsp;%3</span>")
                                  .arg(big.toHtmlEscaped(), balanceUnitColor, RavenUnits::name(unit)));
    ui->labelUnconfirmed->setText(RavenUnits::formatWithUnit(unit, unconfirmedBalance, false, RavenUnits::separatorAlways));
    ui->labelImmature->setText(RavenUnits::formatWithUnit(unit, immatureBalance, false, RavenUnits::separatorAlways));
    ui->labelTotal->setText(RavenUnits::formatWithUnit(unit, balance + unconfirmedBalance + immatureBalance, false, RavenUnits::separatorAlways));
    ui->labelWatchAvailable->setText(RavenUnits::formatWithUnit(unit, watchOnlyBalance, false, RavenUnits::separatorAlways));
    ui->labelWatchPending->setText(RavenUnits::formatWithUnit(unit, watchUnconfBalance, false, RavenUnits::separatorAlways));
    ui->labelWatchImmature->setText(RavenUnits::formatWithUnit(unit, watchImmatureBalance, false, RavenUnits::separatorAlways));
    ui->labelWatchTotal->setText(RavenUnits::formatWithUnit(unit, watchOnlyBalance + watchUnconfBalance + watchImmatureBalance, false, RavenUnits::separatorAlways));

    // only show immature (newly mined) balance if it's non-zero, so as not to complicate things
    // for the non-mining users
    bool showImmature = immatureBalance != 0;
    bool showWatchOnlyImmature = watchImmatureBalance != 0;

    // for symmetry reasons also show immature label when the watch-only one is shown
    ui->immatureTile->setVisible(showImmature || showWatchOnlyImmature);
    ui->labelWatchImmature->setVisible(showWatchOnlyImmature); // show watch-only immature balance
}

// show/hide watch-only labels
void OverviewPage::updateWatchOnlyLabels(bool showWatchOnly)
{
    ui->labelWatchonly->setVisible(showWatchOnly);      // show watch-only label
    ui->lineWatchBalance->setVisible(showWatchOnly);    // show watch-only balance separator line
    ui->labelWatchAvailable->setVisible(showWatchOnly); // show watch-only available balance
    ui->labelWatchPending->setVisible(showWatchOnly);   // show watch-only pending balance
    ui->labelWatchTotal->setVisible(showWatchOnly);     // show watch-only total balance

    if (!showWatchOnly)
        ui->labelWatchImmature->hide();
}

void OverviewPage::setClientModel(ClientModel *model)
{
    this->clientModel = model;
    if(model)
    {
        // Show warning if this is a prerelease version
        connect(model, SIGNAL(alertsChanged(QString)), this, SLOT(updateAlerts(QString)));
        updateAlerts(model->getStatusBarWarnings());

        // Nember: network card
        connect(model, &ClientModel::numBlocksChanged, this, &OverviewPage::updateNetworkBlocks);
        connect(model, &ClientModel::numConnectionsChanged, this, &OverviewPage::updateNetworkConnections);
        updateNetworkBlocks(model->getNumBlocks(), model->getLastBlockDate(), 0, false);
        updateNetworkConnections(model->getNumConnections());
        refreshBlockChart();
    }
}

void OverviewPage::createNetworkCard()
{
    // Network facts as a short list on the balance card, between the
    // balance and the fins (name on the left, value on the right).
    QFrame *netList = new QFrame(ui->frame);
    netList->setObjectName("netList");
    netList->setSizePolicy(QSizePolicy::Preferred, QSizePolicy::Maximum);
    QGridLayout *grid = new QGridLayout(netList);
    grid->setContentsMargins(22, 0, 24, 0);
    grid->setHorizontalSpacing(28);
    grid->setVerticalSpacing(6);

    QLabel *netTitle = new QLabel(tr("Status"), netList);
    netTitle->setProperty("nemberCaption", true);
    labelNetStatus = new QLabel(netList);
    labelNetStatus->setObjectName("labelNetStatus");
    labelNetStatus->setAlignment(Qt::AlignRight | Qt::AlignVCenter);
    grid->addWidget(netTitle, 0, 0);
    grid->addWidget(labelNetStatus, 0, 1);

    auto addRow = [&](int row, const QString &name, QLabel *&value) {
        QLabel *cap = new QLabel(name, netList);
        cap->setProperty("nemberCaption", true);
        value = new QLabel(netList);
        value->setProperty("nemberNetValue", true);
        value->setAlignment(Qt::AlignRight | Qt::AlignVCenter);
        grid->addWidget(cap, row, 0);
        grid->addWidget(value, row, 1);
    };
    addRow(1, tr("Network"), labelNetName);
    addRow(2, tr("Block"), labelNetBlocks);
    addRow(3, tr("Last block"), labelNetLastBlock);
    addRow(4, tr("Connections"), labelNetPeers);
    QLabel *labelAlgo = nullptr;
    addRow(5, tr("Algorithm"), labelAlgo);
    labelAlgo->setText("EmberPow");

    QVBoxLayout *netColumn = new QVBoxLayout();
    netColumn->setContentsMargins(0, 0, 0, 20);
    netColumn->addWidget(netList);
    netColumn->addStretch(1);
    ui->heroLayout->insertLayout(ui->heroLayout->count() - 1, netColumn); // before the fins

    // Card with the block-time fins.
    networkFrame = new QFrame(this);
    networkFrame->setObjectName("chartFrame");
    QVBoxLayout *box = new QVBoxLayout(networkFrame);
    box->setContentsMargins(18, 13, 18, 14);
    box->setSpacing(10);

    QHBoxLayout *head = new QHBoxLayout();
    QLabel *title = new QLabel(tr("Block times, last %1 blocks").arg(BLOCK_CHART_SIZE), networkFrame);
    QLabel *target = new QLabel(tr("dashed line: 60 s target"), networkFrame);
    title->setProperty("nemberCaption", true);
    target->setProperty("nemberCaption", true);
    head->addWidget(title);
    head->addStretch(1);
    head->addWidget(target);
    box->addLayout(head);

    blockChart = new BlockTimeChart(networkFrame);
    blockChart->setToolTip(tr("Time between blocks. The dashed line is the 60-second target."));
    box->addWidget(blockChart);

    const std::string networkId = GetParams().NetworkIDString();
    labelNetName->setText(networkId == CBaseChainParams::MAIN ? tr("Mainnet")
                          : networkId == CBaseChainParams::TESTNET ? tr("Testnet")
                          : QString::fromStdString(networkId));

    // Between the tiles and the transactions.
    ui->pageLayout->insertWidget(ui->pageLayout->indexOf(ui->frame_2), networkFrame);

    // Keep "x min ago" fresh between blocks.
    netAgeTimer = new QTimer(this);
    netAgeTimer->setInterval(30 * 1000);
    connect(netAgeTimer, &QTimer::timeout, this, &OverviewPage::refreshNetworkAge);
    netAgeTimer->start();

    // Redraw the chart at most every two seconds (blocks arrive fast while syncing).
    blockChartTimer = new QTimer(this);
    blockChartTimer->setSingleShot(true);
    blockChartTimer->setInterval(2000);
    connect(blockChartTimer, &QTimer::timeout, this, &OverviewPage::refreshBlockChart);
}

void OverviewPage::updateNetworkBlocks(int count, const QDateTime& blockDate, double nVerificationProgress, bool header)
{
    Q_UNUSED(nVerificationProgress);
    if (header || !labelNetBlocks) return; // header-only progress: blocks unchanged
    labelNetBlocks->setText(QString::number(count));
    netLastBlockDate = blockDate;
    refreshNetworkAge();
    if (blockChartTimer && !blockChartTimer->isActive()) blockChartTimer->start();
}

void OverviewPage::updateNetworkConnections(int count)
{
    if (!labelNetPeers) return;
    labelNetPeers->setText(tr("%n peer(s)", "", count));
}

void OverviewPage::refreshNetworkAge()
{
    if (!labelNetLastBlock || !netLastBlockDate.isValid()) return;
    const qint64 secs = std::max<qint64>(0, netLastBlockDate.secsTo(QDateTime::currentDateTime()));
    labelNetLastBlock->setText(secs < 60 ? tr("just now") : tr("%1 ago").arg(GUIUtil::formatNiceTimeOffset(secs)));
    // Same 90-minute rule the status bar uses for "up to date".
    const bool upToDate = secs < 90 * 60;
    const QColor dot = upToDate ? QColor("#5dca8a") : COLOR_UNCONFIRMED;
    labelNetStatus->setText(QString("<span style='color:%1'>&#9679;</span> %2").arg(dot.name(), upToDate ? tr("Up to date") : tr("Syncing")));
}

void OverviewPage::refreshBlockChart()
{
    if (!blockChart) return;
    std::vector<int> secs;
    {
        // Never block the window on the chain lock; try again shortly instead.
        TRY_LOCK(cs_main, lockMain);
        if (!lockMain) {
            blockChartTimer->start();
            return;
        }
        const CBlockIndex *index = chainActive.Tip();
        while (index && index->pprev && (int)secs.size() < BLOCK_CHART_SIZE) {
            secs.push_back(int(index->GetBlockTime() - index->pprev->GetBlockTime()));
            index = index->pprev;
        }
    }
    std::reverse(secs.begin(), secs.end()); // oldest first
    blockChart->setTimes(secs);
}

void OverviewPage::setWalletModel(WalletModel *model)
{
    this->walletModel = model;
    if(model && model->getOptionsModel())
    {
        // Set up transaction list
        filter.reset(new TransactionFilterProxy());
        filter->setSourceModel(model->getTransactionTableModel());
        filter->setLimit(NUM_ITEMS);
        filter->setDynamicSortFilter(true);
        filter->setSortRole(Qt::EditRole);
        filter->setShowInactive(false);
        filter->sort(TransactionTableModel::Date, Qt::DescendingOrder);

        ui->listTransactions->setModel(filter.get());
        ui->listTransactions->setModelColumn(TransactionTableModel::ToAddress);

        assetFilter.reset(new AssetFilterProxy());
        assetFilter->setSourceModel(model->getAssetTableModel());
        assetFilter->sort(AssetTableModel::AssetNameRole, Qt::DescendingOrder);
        ui->listAssets->setModel(assetFilter.get());
        ui->listAssets->setAutoFillBackground(false);

        ui->assetVerticalSpaceWidget->setStyleSheet("background-color: transparent");
        ui->assetVerticalSpaceWidget2->setStyleSheet("background-color: transparent");


        // Keep up to date with wallet
        setBalance(model->getBalance(), model->getUnconfirmedBalance(), model->getImmatureBalance(),
                   model->getWatchBalance(), model->getWatchUnconfirmedBalance(), model->getWatchImmatureBalance());
        connect(model, SIGNAL(balanceChanged(CAmount,CAmount,CAmount,CAmount,CAmount,CAmount)), this, SLOT(setBalance(CAmount,CAmount,CAmount,CAmount,CAmount,CAmount)));

        connect(model->getOptionsModel(), SIGNAL(displayUnitChanged(int)), this, SLOT(updateDisplayUnit()));

        updateWatchOnlyLabels(model->haveWatchOnly());
        connect(model, SIGNAL(notifyWatchonlyChanged(bool)), this, SLOT(updateWatchOnlyLabels(bool)));
    }

    // update the display unit, to not use the default ("RVN")
    updateDisplayUnit();
}

void OverviewPage::updateDisplayUnit()
{
    if(walletModel && walletModel->getOptionsModel())
    {
        if(currentBalance != -1)
            setBalance(currentBalance, currentUnconfirmedBalance, currentImmatureBalance,
                       currentWatchOnlyBalance, currentWatchUnconfBalance, currentWatchImmatureBalance);

        // Update txdelegate->unit with the current unit
        txdelegate->unit = walletModel->getOptionsModel()->getDisplayUnit();

        ui->listTransactions->update();
    }
}

void OverviewPage::updateAlerts(const QString &warnings)
{
    this->ui->labelAlerts->setVisible(!warnings.isEmpty());
    this->ui->labelAlerts->setText(warnings);
}

void OverviewPage::showOutOfSyncWarning(bool fShow)
{
    ui->labelWalletStatus->setVisible(fShow);
    ui->labelTransactionsStatus->setVisible(fShow);
    if (AreAssetsDeployed()) {
        ui->labelAssetStatus->setVisible(fShow);
    }
}

void OverviewPage::showAssets()
{
    if (AreAssetsDeployed()) {
        ui->assetFrame->show();
        ui->assetBalanceLabel->show();
        ui->labelAssetStatus->show();

        // Disable the vertical space so that listAssets goes to the bottom of the screen
        ui->assetVerticalSpaceWidget->hide();
        ui->assetVerticalSpaceWidget2->hide();
    } else {
        ui->assetFrame->hide();
        ui->assetBalanceLabel->hide();
        ui->labelAssetStatus->hide();

        // Nember: no spacer; the transactions card takes the free space.
        ui->assetVerticalSpaceWidget->hide();
        ui->assetVerticalSpaceWidget2->hide();
    }
}

void OverviewPage::assetSearchChanged()
{
    if (!assetFilter)
        return;
    assetFilter->setAssetNameContains(ui->assetSearch->text());
}

void OverviewPage::openIPFSForAsset(const QModelIndex &index)
{
    // Get the ipfs hash of the asset clicked
    QString ipfshash = index.data(AssetTableModel::AssetIPFSHashRole).toString();
    QString ipfsbrowser = walletModel->getOptionsModel()->getIpfsUrl();

    // If the ipfs hash isn't there or doesn't start with Qm, disable the action item
    if (ipfshash.count() > 0 && ipfshash.indexOf("Qm") == 0 && ipfsbrowser.indexOf("http") == 0)
    {
        QUrl ipfsurl = QUrl::fromUserInput(ipfsbrowser.replace("%s", ipfshash));

        // Create the box with everything.
        if(QMessageBox::Yes == QMessageBox::question(this,
                                                        tr("Open IPFS content?"),
                                                        tr("Open the following IPFS content in your default browser?\n")
                                                        + ipfsurl.toString()
                                                    ))
        {
        QDesktopServices::openUrl(ipfsurl);
        }
    }
}
