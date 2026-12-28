/* ============================================================
* Falkon - Qt web browser
* Copyright (C) 2015-2018 David Rosca <nowrep@gmail.com>
*
* This program is free software: you can redistribute it and/or modify
* it under the terms of the GNU General Public License as published by
* the Free Software Foundation, either version 3 of the License, or
* (at your option) any later version.
*
* This program is distributed in the hope that it will be useful,
* but WITHOUT ANY WARRANTY; without even the implied warranty of
* MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
* GNU General Public License for more details.
*
* You should have received a copy of the GNU General Public License
* along with this program.  If not, see <http://www.gnu.org/licenses/>.
* ============================================================ */

#include "scripts.h"
#include "qztools.h"

#include <QFile>

// Fuyō: the three of Falkon's Scripts (tools/scripts.cpp) the password filling needs, as they
// are, but for qwebchannel.js read here and the one object on Fuyō's channel ("autoFill").

QString Scripts::setupWebChannel()
{
    QString source =  QL1S("(function() {"
                           "%1"
                           ""
                           "function registerExternal(e) {"
                           "    window.external = e;"
                           "    if (window.external) {"
                           "        var event = document.createEvent('Event');"
                           "        event.initEvent('_falkon_external_created', true, true);"
                           "        window._falkon_external = true;"
                           "        document.dispatchEvent(event);"
                           "    }"
                           "}"
                           ""
                           "if (self !== top) {"
                           "    if (top._falkon_external)"
                           "        registerExternal(top.external);"
                           "    else"
                           "        top.document.addEventListener('_falkon_external_created', function() {"
                           "            registerExternal(top.external);"
                           "        });"
                           "    return;"
                           "}"
                           ""
                           "function registerWebChannel() {"
                           "    try {"
                           "        new QWebChannel(qt.webChannelTransport, function(channel) {"
                           "            var external = { autoFill: channel.objects.autoFill };"
                           "            external.extra = {};"
                           "            for (var key in channel.objects) {"
                           "                if (key != 'qz_object' && key.startsWith('qz_')) {"
                           "                    external.extra[key.substr(3)] = channel.objects[key];"
                           "                }"
                           "            }"
                           "            registerExternal(external);"
                           "        });"
                           "    } catch (e) {"
                           "        setTimeout(registerWebChannel, 100);"
                           "    }"
                           "}"
                           "registerWebChannel();"
                           ""
                           "})()");

    QFile js(QSL(":/qtwebchannel/qwebchannel.js"));
    if (!js.open(QFile::ReadOnly))
        return {};
    return source.arg(QString::fromUtf8(js.readAll()));
}

QString Scripts::setupFormObserver()
{
    QString source = QL1S("(function() {"
                          "    let eFormsOld  = [],"
                          "        eFormsDone = [];"
                          ""
                          "    function findUsername(inputs) {"
                          "        let usernameNames = ['user', 'name', 'login'];"
                          ""
                          "        for (let i = 0; i < usernameNames.length; ++i) {"
                          "            for (let j = 0; j < inputs.length; ++j)"
                          "                if (inputs[j].type == 'text' && inputs[j].value.length && inputs[j].name.indexOf(usernameNames[i]) != -1)"
                          "                    return inputs[j].value;"
                          "        }"
                          ""
                          "        for (let i = 0; i < inputs.length; ++i)"
                          "            if (inputs[i].type == 'text' && inputs[i].value.length)"
                          "                return inputs[i].value;"
                          ""
                          "        for (let i = 0; i < inputs.length; ++i)"
                          "            if (inputs[i].type == 'email' && inputs[i].value.length)"
                          "                return inputs[i].value;"
                          ""
                          "        return '';"
                          "    }"
                          ""
                          "    function processForm(eForm) {"
                          "        let data = '';"
                          "        let password = '';"
                          "        let inputs = eForm.getElementsByTagName('input');"
                          ""
                          "        for (let i = 0; i < inputs.length; ++i) {"
                          "            let input = inputs[i];"
                          "            let type = input.type.toLowerCase();"
                          "            if (type != 'text' && type != 'password' && type != 'email')"
                          "                continue;"
                          "            if (!password && type == 'password')"
                          "                password = input.value;"
                          "            data += encodeURIComponent(input.name);"
                          "            data += '=';"
                          "            data += encodeURIComponent(input.value);"
                          "            data += '&';"
                          "        }"
                          ""
                          "        if (!password)"
                          "            return;"
                          ""
                          "        if (eFormsDone.every(e => e != eForm)) {"
                          "            eFormsDone.push(eForm);"
                          "        } else {"
                          "            return;"
                          "        }"
                          ""
                          "        data = data.substring(0, data.length - 1);"
                          "        let url = window.location.href;"
                          "        let username = findUsername(inputs);"
                          "        external.autoFill.formSubmitted(url, username, password, data);"
                          "    }"
                          ""
                          "    function undoForm(eForm) {"
                          "        let i = eFormsDone.indexOf(eForm);"
                          ""
                          "        if (i >= 0) {"
                          "            eFormsDone.splice(i, 1);"
                          "        }"
                          "    }"
                          ""
                          "    function registerForm(eForm) {"
                          "        let eInputs = eForm.getElementsByTagName('input');"
                          ""
                          "        eForm.addEventListener('submit', () => processForm(eForm), true);"
                          ""
                          "        for (let eInput of eInputs) {"
                          "            let type = eInput.type.toLowerCase();"
                          "            "
                          "            if (type == 'password') {"
                          "                eInput.addEventListener('blur', () => processForm(eForm), true);"
                          "                eInput.addEventListener('input', () => undoForm(eForm), true);"
                          "                eInput.addEventListener('keydown', () => event.keyCode === 13 && processForm(eForm), true);"
                          "            }"
                          "        }"
                          "    }"
                          ""
                          "    setInterval(() => {"
                          "        try {"
                          "            let eFormsNew = Array.from(document.forms);"
                          ""
                          "            for (let eFormNew of eFormsNew) {"
                          "                if (eFormsOld.every(e => e != eFormNew)) {"
                          "                    eFormsOld.push(eFormNew);"
                          "                    registerForm(eFormNew);"
                          "                }"
                          "            }"
                          ""
                          "        } catch (e) {}"
                          "    }, 100);"
                          "})()");

    return source;
}

// « Fuyō »: in that site's page only: another may have come before the script runs.
QString Scripts::completeFormData(const QByteArray &data, const QUrl &site)
{
    QString source = QL1S("(function() {"
                          "if (location.protocol + '//' + location.host !== '%2') return;"
                          "var data = '%1'.split('&');"
                          "var inputs = document.getElementsByTagName('input');"
                          ""
                          "for (var i = 0; i < data.length; ++i) {"
                          "    var pair = data[i].split('=');"
                          "    if (pair.length != 2)"
                          "        continue;"
                          "    var key = decodeURIComponent(pair[0]);"
                          "    var val = decodeURIComponent(pair[1]);"
                          "    for (var j = 0; j < inputs.length; ++j) {"
                          "        var input = inputs[j];"
                          "        var type = input.type.toLowerCase();"
                          "        if (type != 'text' && type != 'password' && type != 'email')"
                          "            continue;"
                          "        if (input.name == key && input.name != '') {"
                          "            input.value = val;"
                          "            input.dispatchEvent(new Event('change'));"
                          "        }"
                          "    }"
                          "}"
                          ""
                          "})()");

    const QString origin = site.scheme() + QL1S("://") + site.host(QUrl::FullyEncoded)
                         + (site.port() == -1 ? QString() : QL1C(':') + QString::number(site.port()));
    return source.arg(QzTools::escapeJsString(QString::fromUtf8(data)), QzTools::escapeJsString(origin));
}
