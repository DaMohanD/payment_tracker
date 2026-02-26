(function () {
  function normalize(str) {
    return String(str || '').toLowerCase().trim();
  }

  function attachCombo(root) {
    const select = root.querySelector('select');
    const textInput = root.querySelector('input[type="text"]');
    if (!select || !textInput) return;

    // ── Build DOM ──────────────────────────────────────────────────
    // Wrap the text input in .combo-field and inject the chevron icon
    const field = document.createElement('div');
    field.className = 'combo-field';
    textInput.parentNode.insertBefore(field, textInput);
    field.appendChild(textInput);

    const chevron = document.createElement('i');
    chevron.className = 'bi bi-chevron-down combo-chevron';
    field.appendChild(chevron);

    // Floating <ul> option list (sibling of .combo-field, inside .combo-search)
    const list = document.createElement('ul');
    list.className = 'combo-list';
    root.appendChild(list);

    // ── Helpers ────────────────────────────────────────────────────
    function syncDisplay() {
      const opt = select.options[select.selectedIndex];
      textInput.value = (opt && opt.value) ? opt.textContent.trim() : '';
    }

    function buildList(query) {
      const q = normalize(query);
      list.innerHTML = '';
      let count = 0;

      Array.from(select.options).forEach(function (opt, i) {
        if (i === 0) return; // skip the placeholder option
        if (q && !normalize(opt.textContent).includes(q)) return;

        const li = document.createElement('li');
        li.textContent = opt.textContent.trim();
        li.dataset.value = opt.value;
        if (opt.value === select.value) li.classList.add('active');

        // mousedown (not click) so it fires before the input's blur event
        li.addEventListener('mousedown', function (e) {
          e.preventDefault(); // keep focus on the text input
          confirmSelection(opt.value, opt.textContent.trim());
        });

        list.appendChild(li);
        count++;
      });

      if (count === 0) {
        const li = document.createElement('li');
        li.className = 'combo-empty';
        li.textContent = q ? 'No matches' : 'No options';
        list.appendChild(li);
      }
    }

    function openList() {
      buildList(textInput.value);
      list.classList.add('open');
      field.classList.add('combo-open');
    }

    function closeList() {
      list.classList.remove('open');
      field.classList.remove('combo-open');
    }

    function confirmSelection(value, label) {
      select.value = value;
      textInput.value = label;
      // Fire change so external listeners (e.g. vendor → renderBills) still work
      select.dispatchEvent(new Event('change', { bubbles: true }));
      closeList();
    }

    // ── Events ─────────────────────────────────────────────────────
    // Open on focus (click or tab into)
    textInput.addEventListener('focus', openList);

    // Re-filter as the user types
    textInput.addEventListener('input', function () {
      buildList(textInput.value);
      if (!list.classList.contains('open')) openList();
    });

    // Close on blur; restore display to last confirmed selection
    textInput.addEventListener('blur', function () {
      setTimeout(function () {
        closeList();
        syncDisplay();
      }, 150);
    });

    // Keyboard: ↑ ↓ navigate, Enter confirm, Escape close
    textInput.addEventListener('keydown', function (e) {
      const isOpen = list.classList.contains('open');
      const items = Array.from(list.querySelectorAll('li:not(.combo-empty)'));
      const activeIdx = items.findIndex(function (li) {
        return li.classList.contains('active');
      });

      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        if (!isOpen) { openList(); return; }
        const next = e.key === 'ArrowDown'
          ? (items[activeIdx + 1] || items[0])
          : (items[activeIdx - 1] || items[items.length - 1]);
        if (next) {
          items.forEach(function (li) { li.classList.remove('active'); });
          next.classList.add('active');
          next.scrollIntoView({ block: 'nearest' });
        }

      } else if (e.key === 'Enter') {
        e.preventDefault();
        if (isOpen) {
          const active = list.querySelector('li.active');
          if (active) confirmSelection(active.dataset.value, active.textContent);
          else closeList();
        }

      } else if (e.key === 'Escape') {
        closeList();
        syncDisplay();
      }
    });

    // Initialise display with any pre-selected value
    syncDisplay();
  }

  document.addEventListener('DOMContentLoaded', function () {
    document.querySelectorAll('.combo-search').forEach(attachCombo);
  });
})();
