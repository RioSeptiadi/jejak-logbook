document.querySelectorAll("[data-open]").forEach(function (b) {
  b.addEventListener("click", function () {
    document.getElementById(b.dataset.open).classList.add("on");
  });
});
document.querySelectorAll("[data-close]").forEach(function (b) {
  b.addEventListener("click", function () {
    b.closest(".modal").classList.remove("on");
  });
});
document.querySelectorAll(".modal").forEach(function (m) {
  m.addEventListener("mousedown", function (e) {
    if (e.target === m) m.classList.remove("on");
  });
});

function pad(n) { return String(n).padStart(2, "0"); }
function tick() {
  document.querySelectorAll("[data-timer]").forEach(function (el) {
    var start = new Date(el.dataset.timer.replace(" ", "T")).getTime();
    var s = Math.max(0, Math.floor((Date.now() - start) / 1000));
    el.textContent = pad(Math.floor(s / 3600)) + ":" + pad(Math.floor(s / 60) % 60) + ":" + pad(s % 60);
  });
}
tick();
setInterval(tick, 1000);

var notes = document.getElementById("notes");
if (notes) {
  var state = document.getElementById("notes-state");
  var t = null;
  notes.addEventListener("input", function () {
    state.textContent = "Saving...";
    clearTimeout(t);
    t = setTimeout(function () {
      var fd = new FormData();
      fd.append("notes", notes.value);
      fetch(notes.dataset.url, { method: "POST", body: fd }).then(function () {
        state.textContent = "Saved";
      });
    }, 600);
  });
}

document.addEventListener("keydown", function (e) {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
    e.preventDefault();
    var s = document.getElementById("q");
    if (s) s.focus();
  }
});

document.querySelectorAll("[data-expand]").forEach(function (btn) {
  btn.addEventListener("click", function () {
    var row = document.getElementById("exp-" + btn.dataset.expand);
    row.style.display = row.style.display === "table-row" ? "none" : "table-row";
    btn.textContent = row.style.display === "table-row" ? "▾" : "▸";
  });
});

document.querySelectorAll("[data-tab]").forEach(function (btn) {
  btn.addEventListener("click", function () {
    document.querySelectorAll("[data-tab]").forEach(function (b) { b.classList.remove("on"); });
    btn.classList.add("on");
    document.querySelectorAll(".tabpane").forEach(function (p) { p.style.display = "none"; });
    document.getElementById("pane-" + btn.dataset.tab).style.display = "block";
  });
});
