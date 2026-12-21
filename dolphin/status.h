#pragma once

#include <QDir>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QStandardPaths>
#include <QUrl>
#include <signal.h>

namespace Drift {
inline QString manifest()
{
    return QStandardPaths::writableLocation(QStandardPaths::RuntimeLocation) + QStringLiteral("/drift-drive/dolphin.json");
}

inline QJsonArray readEntries()
{
    QFile file(manifest());
    if (!file.open(QIODevice::ReadOnly) || file.size() > 8 * 1024 * 1024)
        return {};
    const auto json = QJsonDocument::fromJson(file.readAll()).object();
    const int pid = json.value("pid").toInt();
    if (pid <= 1 || kill(pid, 0) != 0)
        return {};
    return json.value("entries").toArray();
}

inline QJsonObject match(const QJsonArray &entries, const QUrl &url)
{
    if (!url.isLocalFile())
        return {};
    const auto path = QDir::cleanPath(url.toLocalFile());
    for (const auto value : entries) {
        auto item = value.toObject();
        const auto base = item.value("path").toString();
        if (base.isEmpty() || !base.startsWith('/') || base == "/")
            continue;
        if (path == base || path.startsWith(base + '/')) {
            item["exact"] = path == base;
            return item;
        }
    }
    return {};
}
}
