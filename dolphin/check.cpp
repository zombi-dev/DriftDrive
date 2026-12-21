#include "status.h"
#include <KAbstractFileItemActionPlugin>
#include <KFileItemListProperties>
#include <KFileItem>
#include <KFileItemActions>
#include <KOverlayIconPlugin>
#include <KPluginFactory>
#include <KPluginMetaData>
#include <QApplication>
#include <QMenu>
#include <QPluginLoader>
#include <QDebug>

int main(int argc, char **argv)
{
    QApplication app(argc,argv);
    if (argc != 4)
        return 2;
    const auto url = QUrl::fromLocalFile(argv[1]);
    const auto meta = KPluginMetaData::findPluginById("kf6/kfileitemaction", "driftactions");
    if (!meta.isValid())
        return 3;
    auto result = KPluginFactory::instantiatePlugin<KAbstractFileItemActionPlugin>(meta);
    if (!result.plugin)
        return 4;
    QWidget parent;
    const auto actions = result.plugin->actions(KFileItemListProperties(KFileItemList{KFileItem(url)}), &parent);
    if (actions.isEmpty() || !actions.first()->menu())
        return 5;
    QStringList names;
    for (const auto action : actions.first()->menu()->actions())
        names << action->text();
    qInfo() << names;
    if (!names.contains(QString::fromUtf8(argv[3])))
        return 6;
    KFileItemActions service;
    service.setParentWidget(&parent);
    service.setItemListProperties(KFileItemListProperties(KFileItemList{KFileItem(url)}));
    QMenu menu;
    service.addActionsTo(&menu, KFileItemActions::MenuActionSource::Plugins);
    const auto contains = [](const auto &self, const QMenu *m) -> bool {
        for (const auto act : m->actions()) {
            if (act->text() == "Drift Drive" || (act->menu() && self(self, act->menu())))
                return true;
        }
        return false;
    };
    if (!contains(contains, &menu))
        return 8;
    for (const auto &data : KPluginMetaData::findPlugins("kf6/overlayicon", {}, KPluginMetaData::AllowEmptyMetaData)) {
        if (!data.fileName().contains("driftoverlay"))
            continue;
        auto plugin = qobject_cast<KOverlayIconPlugin *>(QPluginLoader(data.fileName()).instance());
        if (plugin && plugin->getOverlays(url).contains(QString::fromUtf8(argv[2]))
                   && plugin->getOverlays(QUrl::fromLocalFile("/unrelated")).isEmpty()) {
            qInfo() << "Correct overlay" << argv[2];
            return 0;
        }
    }
    return 7;
}
