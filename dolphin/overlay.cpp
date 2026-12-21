#include "status.h"
#include <KOverlayIconPlugin>
#include <QHash>
#include <QTimer>

class DriftOverlay final : public KOverlayIconPlugin
{
    Q_OBJECT
    Q_PLUGIN_METADATA(IID "org.kde.overlayicon.driftdrive")
public:
    DriftOverlay() : entries(Drift::readEntries())
    {
        connect(&timer, &QTimer::timeout, this, [this] {
            const auto next = Drift::readEntries();
            if (entries == next)
                return;
            entries = next;
            const auto previous = visible;
            for (auto it = previous.cbegin(); it != previous.cend(); ++it) {
                const auto current = getOverlays(it.key());
                if (current != it.value())
                    Q_EMIT overlaysChanged(it.key(), current);
            }
        });
        timer.start(2000);
    }

    QStringList getOverlays(const QUrl &url) override
    {
        if (!url.isLocalFile())
            return {};
        const auto badge = Drift::match(entries, url).value("badge").toString();
        const QStringList result = badge.isEmpty() ? QStringList{} : QStringList{badge};
        if (visible.size() >= 4096)
            visible.clear();
        visible.insert(url, result);
        return result;
    }
private:
    QJsonArray entries;
    QHash<QUrl, QStringList> visible;
    QTimer timer;
};

#include "overlay.moc"
