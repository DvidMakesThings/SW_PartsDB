// Shared behaviour of the engineering (Designs / Prototypes / Builds) pages.
(function () {
  // Multi-file upload: one role selector per chosen file, preselected from the filename.
  document.querySelectorAll('.multi-upload-input').forEach(function (input) {
    var roles = JSON.parse(input.dataset.roles);
    var rules = JSON.parse(input.dataset.rules);
    var keys = roles.map(function (pair) { return pair[0]; });
    var list = input.closest('form').querySelector('.multi-upload-list');

    function guess(name) {
      for (var i = 0; i < rules.length; i++) {
        if (new RegExp(rules[i][0], 'i').test(name)) return rules[i][1];
      }
      return 'notes';
    }

    input.addEventListener('change', function () {
      list.innerHTML = '';
      Array.prototype.forEach.call(input.files, function (file, i) {
        var row = document.createElement('div');
        row.className = 'multi-upload-row';
        var name = document.createElement('span');
        name.textContent = file.name;
        var select = document.createElement('select');
        select.name = 'role_' + i;
        select.setAttribute('aria-label', 'Role of ' + file.name);
        var role = guess(file.name);
        if (keys.indexOf(role) < 0) role = keys.indexOf('notes') >= 0 ? 'notes' : keys[0];
        roles.forEach(function (pair) {
          var option = document.createElement('option');
          option.value = pair[0];
          option.textContent = pair[1];
          option.selected = pair[0] === role;
          select.appendChild(option);
        });
        var description = document.createElement('input');
        description.type = 'text';
        description.name = 'desc_' + i;
        description.maxLength = 500;
        description.placeholder = 'Description (optional)';
        description.setAttribute('aria-label', 'Description of ' + file.name);
        row.appendChild(name);
        row.appendChild(select);
        row.appendChild(description);
        list.appendChild(row);
      });
    });
  });

  // BOM part fields: suggest existing parts while typing.
  var bomList = document.getElementById('bomParts');
  var bomTimer = null;
  document.querySelectorAll('input.bom-part').forEach(function (input) {
    input.addEventListener('input', function () {
      clearTimeout(bomTimer);
      var q = input.value.trim();
      if (q.length < 2 || !bomList) return;
      bomTimer = setTimeout(function () {
        fetch('/ui-api/search?q=' + encodeURIComponent(q))
          .then(function (r) { return r.json(); })
          .then(function (parts) {
            bomList.innerHTML = '';
            parts.forEach(function (p) {
              var option = document.createElement('option');
              option.value = p.dmtuid;
              option.label = [p.mpn || p.value, p.manufacturer, p.description].filter(Boolean).join(' | ');
              bomList.appendChild(option);
            });
          })
          .catch(function () {});
      }, 200);
    });
  });

  // Return to the same scroll position after a form reloads the page (not after errors).
  var KEY = 'engScroll:' + location.pathname;
  document.querySelectorAll('.engineering form[method="post"]').forEach(function (form) {
    form.addEventListener('submit', function (e) {
      if (!e.defaultPrevented) {
        sessionStorage.setItem(KEY, JSON.stringify({ y: window.scrollY, t: Date.now() }));
      }
    });
  });
  var saved = JSON.parse(sessionStorage.getItem(KEY) || 'null');
  sessionStorage.removeItem(KEY);
  if (saved && Date.now() - saved.t < 60000 && !document.querySelector('.flash-danger')) {
    window.scrollTo(0, saved.y);
  }
})();
