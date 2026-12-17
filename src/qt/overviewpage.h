// Copyright (c) 2011-2016 The Bitcoin Core developers
// Copyright (c) 2017-2021 The Raven Core developers
// Copyright (c) 2026 Nember developers
// Distributed under the MIT software license, see the accompanying
// file COPYING or http://www.opensource.org/licenses/mit-license.php.

#ifndef RAVEN_QT_OVERVIEWPAGE_H
#define RAVEN_QT_OVERVIEWPAGE_H

#include "amount.h"

#include <QDateTime>
#include <QSortFilterProxyModel>
#include <QWidget>
#include <QMenu>
#include <memory>

class ClientModel;
class TransactionFilterProxy;
class TxViewDelegate;
class PlatformStyle;
class WalletModel;
class AssetFilterProxy;

class AssetViewDelegate;
class BlockTimeChart;

namespace Ui {
    class OverviewPage;
}

QT_BEGIN_NAMESPACE
class QFrame;
class QLabel;
class QTimer;
class QModelIndex;
QT_END_NAMESPACE

/** Overview ("home") page widget */
class OverviewPage : public QWidget
{
    Q_OBJECT

public:
    explicit OverviewPage(const PlatformStyle *platformStyle, QWidget *parent = 0);
    ~OverviewPage();

    void setClientModel(ClientModel *clientModel);
    void setWalletModel(WalletModel *walletModel);
    void showOutOfSyncWarning(bool fShow);
    void showAssets();

    bool eventFilter(QObject *object, QEvent *event);
    void openIPFSForAsset(const QModelIndex &index);

public Q_SLOTS:
    void updateNetworkBlocks(int count, const QDateTime& blockDate, double nVerificationProgress, bool header);
    void updateNetworkConnections(int count);
            void setBalance(const CAmount& balance, const CAmount& unconfirmedBalance, const CAmount& immatureBalance,
                            const CAmount& watchOnlyBalance, const CAmount& watchUnconfBalance, const CAmount& watchImmatureBalance);

    Q_SIGNALS:
            void transactionClicked(const QModelIndex &index);
    void assetSendClicked(const QModelIndex &index);
    void assetIssueSubClicked(const QModelIndex &index);
    void assetIssueUniqueClicked(const QModelIndex &index);
    void assetReissueClicked(const QModelIndex &index);
    void outOfSyncWarningClicked();
    /** Nember: the Send and Receive buttons on the balance card. */
    void sendCoinsClicked();
    void receiveCoinsClicked();

private:
    Ui::OverviewPage *ui;
    ClientModel *clientModel;

    /** Nember: network card (block, last block, peers, status). Read-only;
        filled from ClientModel signals the status bar already uses. */
    QFrame *networkFrame = nullptr;
    QLabel *labelNetName = nullptr;
    QLabel *labelNetBlocks = nullptr;
    QLabel *labelNetLastBlock = nullptr;
    QLabel *labelNetPeers = nullptr;
    QLabel *labelNetStatus = nullptr;
    QDateTime netLastBlockDate;
    QTimer *netAgeTimer = nullptr;
    /** Nember: block times of the last blocks, drawn as glowing fins. */
    BlockTimeChart *blockChart = nullptr;
    QTimer *blockChartTimer = nullptr;
    QString balanceUnitColor;
    void createNetworkCard();
    void refreshNetworkAge();
    void refreshBlockChart();
    WalletModel *walletModel;
    CAmount currentBalance;
    CAmount currentUnconfirmedBalance;
    CAmount currentImmatureBalance;
    CAmount currentWatchOnlyBalance;
    CAmount currentWatchUnconfBalance;
    CAmount currentWatchImmatureBalance;

    TxViewDelegate *txdelegate;
    std::unique_ptr<TransactionFilterProxy> filter;
    std::unique_ptr<AssetFilterProxy> assetFilter;

    AssetViewDelegate *assetdelegate;
    QMenu *contextMenu;
    QAction *sendAction;
    QAction *issueSub;
    QAction *issueUnique;
    QAction *reissue;
    QAction *openURL;
    QAction *copyHashAction;


private Q_SLOTS:
    void updateDisplayUnit();
    void handleTransactionClicked(const QModelIndex &index);
    void handleAssetRightClicked(const QModelIndex &index);
    void updateAlerts(const QString &warnings);
    void updateWatchOnlyLabels(bool showWatchOnly);
    void handleOutOfSyncWarningClicks();
    void assetSearchChanged();
};

#endif // RAVEN_QT_OVERVIEWPAGE_H
