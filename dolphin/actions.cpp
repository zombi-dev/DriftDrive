#include "status.h"
#include <KAbstractFileItemActionPlugin>
#include <KFileItemListProperties>
#include <KPluginFactory>
#include <QAction>
#include <QMenu>
#include <QProcess>
#include <QWidget>

class DriftActions final : public KAbstractFileItemActionPlugin
{
    Q_OBJECT
public:
    explicit DriftActions(QObject *parent, const QVariantList &)
        : KAbstractFileItemActionPlugin(parent) {}

    QList<QAction *> actions(const KFileItemListProperties &items, QWidget *parent) override
    {
        const auto urls = items.urlList();
        if (urls.size() != 1)
            return {};
        const auto item = Drift::match(Drift::readEntries(), urls.first());
        if (item.isEmpty())
            return {};
        const auto path = urls.first().toLocalFile();
        const auto local = QDir::homePath() + QStringLiteral("/.local/bin/drift-drive");
        const auto exe = QFileInfo(local).isExecutable() ? local : QStandardPaths::findExecutable("drift-drive");
        if (exe.isEmpty())
            return {};
        auto menu = new QMenu(tr("Drift Drive"), parent);
        menu->setIcon(QIcon::fromTheme("io.github.zombi_dev.DriftDrive"));
        auto add = [=](QString icon, QString label, QString verb) {
            auto action = menu->addAction(QIcon::fromTheme(icon), label);
            QObject::connect(action, &QAction::triggered, action, [=] {
                QProcess::startDetached(exe, {"--drive-action=" + verb, "--local-path=" + path});
            });
        };
        const auto kind = item.value("kind").toString();
        const bool exact = item.value("exact").toBool();
        if (kind == "stream" && !exact)
            add("folder-download", tr("Make available offline"), "pin");
        if (kind == "pin") {
            add("folder-open", tr("Open offline copy"), "offline");
            if (exact)
                add("edit-delete", tr("Remove offline pin…"), "unpin");
        }
        if (kind != "stream")
            add("view-refresh", tr("Sync now"), "sync");
        add("document-open-remote", tr("Open in Google Drive"), "open");
        add("edit-copy", tr("Copy Drive link"), "copy");
        add("document-share", tr("Manage sharing…"), "share");
        return {menu->menuAction()};
    }
};

K_PLUGIN_CLASS_WITH_JSON(DriftActions, "actions.json")
#include "actions.moc"
