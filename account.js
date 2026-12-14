"use strict";

/* =========================================================
   account.js – Διαχείριση λογαριασμού χρήστη
   Φορτώνεται σε όλες τις σελίδες ΠΡΙΝ από το app.js.
   ========================================================= */

function loginLink() {
  const path = location.pathname.split("/").pop() || "index.html";
  const current = path + location.search;
  return "login.html?next=" + encodeURIComponent(current);
}

// Καλούμε μία φορά το GET /api/me και κρατάμε το Promise με τον χρήστη ή null
const currentUser = (async () => {
  try {
    const res = await fetch("api/me");
    const type = res.headers.get("Content-Type") || "";
    if (res.ok && type.includes("application/json")) {
      return await res.json();
    }
  } catch (e) {
    // Σε περίπτωση σφάλματος δικτύου επιστρέφουμε null
  }
  return null;
})();

// Ενημέρωση του <li id="account"> στο μενού κάθε σελίδας
currentUser.then((user) => {
  const accountLi = document.getElementById("account");
  if (!accountLi) return;

  accountLi.textContent = "";
  if (!user) {
    const a = document.createElement("a");
    a.href = loginLink();
    a.textContent = "Σύνδεση";
    accountLi.appendChild(a);
  } else {
    const span = document.createElement("span");
    span.textContent = user.name + " ";

    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "koumpi";
    btn.textContent = "Αποσύνδεση";
    btn.addEventListener("click", async () => {
      try {
        await fetch("api/logout", { method: "POST" });
      } finally {
        location.href = "index.html";
      }
    });

    accountLi.append(span, btn);
  }
});

// Ασφαλής ανακατεύθυνση μετά από login/register (μόνο σελίδες του ίδιου site)
function getSafeNextUrl() {
  const params = new URLSearchParams(location.search);
  const next = params.get("next");
  if (!next) return "index.html";
  try {
    const url = new URL(next, location.href);
    // Επιτρέπουμε μόνο ίδιο origin και αποφεύγουμε ανακατεύθυνση πίσω σε login/register
    if (
      url.origin === location.origin &&
      !url.pathname.endsWith("login.html") &&
      !url.pathname.endsWith("register.html")
    ) {
      return url.pathname + url.search + url.hash;
    }
  } catch (e) {
    // Άκυρο URL
  }
  return "index.html";
}

// Λογική φόρμας σύνδεσης (login.html)
const formaLogin = document.getElementById("forma-login");
if (formaLogin) {
  formaLogin.addEventListener("submit", async (e) => {
    e.preventDefault();
    const minimaServer = document.getElementById("minima-server");
    minimaServer.textContent = "";

    const email = document.getElementById("login-email").value.trim();
    const password = document.getElementById("login-password").value;

    try {
      const res = await fetch("api/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password })
      });
      const type = res.headers.get("Content-Type") || "";
      const data = type.includes("application/json") ? await res.json() : {};

      if (res.ok) {
        location.href = getSafeNextUrl();
      } else {
        minimaServer.textContent = data.error || "Λάθος email ή κωδικός.";
      }
    } catch (err) {
      minimaServer.textContent = "Ο server δεν απαντά. Δοκιμάστε ξανά σε λίγο.";
    }
  });
}

// Λογική φόρμας εγγραφής (register.html)
const formaRegister = document.getElementById("forma-register");
if (formaRegister) {
  formaRegister.addEventListener("submit", async (e) => {
    e.preventDefault();
    const minimaServer = document.getElementById("minima-server");
    minimaServer.textContent = "";

    const name = document.getElementById("reg-name").value.trim();
    const email = document.getElementById("reg-email").value.trim();
    const password = document.getElementById("reg-password").value;

    try {
      const res = await fetch("api/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name, email, password })
      });
      const type = res.headers.get("Content-Type") || "";
      const data = type.includes("application/json") ? await res.json() : {};

      if (res.ok) {
        location.href = getSafeNextUrl();
      } else {
        minimaServer.textContent = data.error || "Σφάλμα κατά την εγγραφή.";
      }
    } catch (err) {
      minimaServer.textContent = "Ο server δεν απαντά. Δοκιμάστε ξανά σε λίγο.";
    }
  });
}