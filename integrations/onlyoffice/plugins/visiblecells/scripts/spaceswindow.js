/*
 * The window "Extra spaces" of "Visible cells" (P275, temporary until ONLYOFFICE/DocumentServer#4041 is fixed). It only
 * shows what the plugin sends and sends back the person's choice; the plugin does the reading and the writing.
 *   ask   the note on opening: "N cells have extra spaces at the start or end."  Review, Not now
 *   list  one ticked line per value and column; "Clean ticked", Cancel
 *   note  "N cells cleaned. Ctrl+Z brings them back." (where the plugin cannot write into the editor's page)
 */
(function (window, document) {
    'use strict';
    var plugin = window.Asc.plugin;
    var $ = function (id) { return document.getElementById(id); };
    var send = function (name, data) { plugin.sendToPlugin(name, data === undefined ? '' : data); };

    function show(part) {
        ['ask', 'list', 'note'].forEach(function (id) { $(id).hidden = id !== part; });
    }

    function ticked() {
        var out = [];
        var boxes = $('lines').querySelectorAll('input[type=checkbox]');
        for (var i = 0; i < boxes.length; i++) {
            if (boxes[i].checked) {
                out.push(Number(boxes[i].getAttribute('data-line')));
            }
        }
        return out;
    }

    function renderList(data) {
        var holder = $('lines');
        holder.textContent = '';
        var sheet = null;
        (data.lines || []).forEach(function (line, i) {
            if (data.showSheets && line.sheet !== sheet) {
                sheet = line.sheet;
                var head = document.createElement('div');
                head.className = 'sheet';
                head.textContent = sheet;
                holder.appendChild(head);
            }
            var label = document.createElement('label');
            var box = document.createElement('input');
            box.type = 'checkbox';
            box.checked = true;
            box.setAttribute('data-line', String(i));
            box.onchange = function () { $('clean').disabled = ticked().length === 0; };
            label.appendChild(box);
            label.appendChild(document.createTextNode(line.text));
            label.title = line.text;
            holder.appendChild(label);
        });
        $('clean').disabled = ticked().length === 0;
    }

    plugin.attachEvent('visiblecellsSpacesShow', function (data) {
        if (!data) {
            return;
        }
        if (data.mode === 'ask') {
            $('ask-text').textContent = data.text;
            show('ask');
            $('review').focus();
        } else if (data.mode === 'list') {
            renderList(data);
            show('list');
            $('clean').focus();
        } else {
            $('note-text').textContent = data.text;
            show('note');
        }
    });

    plugin.init = function () {
        send('visiblecellsSpacesReady');
    };
    plugin.onThemeChanged = function (theme) {
        plugin.onThemeChangedBase(theme);
    };
    plugin.attachEvent('onThemeChanged', function (theme) {
        plugin.onThemeChanged(theme);
    });

    $('review').onclick = function () { send('visiblecellsSpacesReview'); };
    $('not-now').onclick = function () { send('visiblecellsSpacesClose'); };
    $('cancel').onclick = function () { send('visiblecellsSpacesClose'); };
    $('clean').onclick = function () {
        var lines = ticked();
        if (lines.length) {
            send('visiblecellsSpacesClean', lines);
        }
    };
}(window, document));
