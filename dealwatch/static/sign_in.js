import { watchlist } from "./watchlist.js";
import { isForeground, onForeground } from "./foreground.js";

const byId = (id) => document.getElementById(id);
const phoneForm = byId("phone-form");
const phone = byId("phone");
const codeForm = byId("code-form");
const status = byId("status");
const resend = byId("resend");
let auth;
let firebaseAuth;
let captcha;
let confirmation;
let requestedPhone;
let resendAt = 0;
let busy = false;
let pendingUser = null;
let verificationInFlight = false;

const messages = {
  "auth/invalid-phone-number": "Enter a valid 10-digit Indian mobile number.",
  "auth/invalid-verification-code": "That code is incorrect. Check the SMS and try again.",
  "auth/code-expired": "That code has expired. Request a new one.",
  "auth/session-expired": "That code has expired. Request a new one.",
  "auth/too-many-requests": "Too many attempts. Wait before trying again.",
  "auth/quota-exceeded": "SMS verification is temporarily at capacity. Try again later.",
  "auth/captcha-check-failed": "The reCAPTCHA check failed. Try requesting a new code.",
  "auth/unauthorized-domain": "Phone sign-in is unavailable on this domain.",
  "auth/network-request-failed": "Check your connection and try again.",
};

function showError(error) {
  status.textContent = messages[error.code] || "Verification is unavailable. Try again shortly.";
}

function setButtons() {
  byId("send").disabled = !auth || busy;
  byId("confirm").disabled = busy || !confirmation;
  byId("change").disabled = busy;
  const seconds = Math.max(0, Math.ceil((resendAt - Date.now()) / 1000));
  resend.disabled = busy || seconds > 0;
  resend.textContent = seconds ? `Resend in ${seconds}s` : "Resend code";
}

function backToPhone() {
  confirmation = null;
  requestedPhone = null;
  codeForm.reset();
  codeForm.hidden = true;
  phoneForm.hidden = false;
  setButtons();
}

async function requestCode(number) {
  if (busy || Date.now() < resendAt) {
    status.textContent = "Wait before requesting another code.";
    return;
  }
  busy = true;
  setButtons();
  status.textContent = "Requesting a verification code…";
  try {
    captcha?.clear();
    captcha = new firebaseAuth.RecaptchaVerifier(auth, "captcha", { size: "invisible" });
    confirmation = await firebaseAuth.signInWithPhoneNumber(auth, number, captcha);
    requestedPhone = number;
    resendAt = Date.now() + 60_000;
    phoneForm.hidden = true;
    codeForm.hidden = false;
    codeForm.reset();
    byId("code").focus();
    status.textContent = "Enter the six-digit code.";
  } catch (error) {
    showError(error);
  } finally {
    captcha?.clear();
    captcha = null;
    busy = false;
    setButtons();
  }
}

phone.addEventListener("input", () => {
  const digits = phone.value.replace(/[^0-9]/g, "").slice(0, 10);
  if (phone.value !== digits) phone.value = digits;
});

phone.addEventListener("paste", (event) => {
  const pasted = event.clipboardData.getData("text").replace(/[\s()-]/g, "");
  if (/^\+91[0-9]{10}$/.test(pasted)) {
    event.preventDefault();
    phone.value = pasted.slice(3);
  }
});

phoneForm.addEventListener("submit", (event) => {
  event.preventDefault();
  if (auth && /^[0-9]{10}$/.test(phone.value)) void requestCode(`+91${phone.value}`);
});

resend.addEventListener("click", () => {
  if (requestedPhone) void requestCode(requestedPhone);
});

byId("change").addEventListener("click", () => {
  backToPhone();
  byId("phone").focus();
  status.textContent = "";
});

codeForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (busy || !confirmation) return;
  busy = true;
  setButtons();
  status.textContent = "Verifying…";
  try {
    await confirmation.confirm(byId("code").value.trim());
  } catch (error) {
    showError(error);
  } finally {
    busy = false;
    setButtons();
  }
});

byId("sign-out").addEventListener("click", async () => {
  try {
    await firebaseAuth.signOut(auth);
    status.textContent = "Signed out.";
  } catch (error) {
    showError(error);
  }
});

async function start() {
  const response = await fetch("/auth/config");
  if (!response.ok) throw new Error("Firebase configuration unavailable");
  const { firebase, emulatorUrl } = await response.json();
  const [firebaseApp, authSdk] = await Promise.all([
    import("https://www.gstatic.com/firebasejs/13.4.0/firebase-app.js"),
    import("https://www.gstatic.com/firebasejs/13.4.0/firebase-auth.js"),
  ]);
  firebaseAuth = authSdk;
  const client = firebaseAuth.getAuth(firebaseApp.initializeApp(firebase));
  if (emulatorUrl) {
    firebaseAuth.connectAuthEmulator(client, emulatorUrl, { disableWarnings: true });
  }
  await firebaseAuth.setPersistence(client, firebaseAuth.browserSessionPersistence);
  auth = client;
  firebaseAuth.onIdTokenChanged(auth, async (user) => {
    pendingUser = user;
    if (!user) {
      backToPhone();
      watchlist.disconnect();
      byId("login").hidden = false;
      byId("account").hidden = true;
      return;
    }
    await verifyPendingUser();
  });
  async function verifyPendingUser() {
    if (!pendingUser || !isForeground() || verificationInFlight) return;
    const user = pendingUser;
    pendingUser = null;
    verificationInFlight = true;
    try {
      const headers = { Authorization: `Bearer ${await user.getIdToken()}` };
      if (auth.currentUser?.uid !== user.uid) return;
      if (!isForeground()) { pendingUser ||= user; return; }
      const result = await fetch("/api/session", { headers });
      if (auth.currentUser?.uid !== user.uid) return;
      if (!result.ok) {
        if (result.status === 401) await firebaseAuth.signOut(auth);
        status.textContent = result.status === 401
          ? "Your session expired. Sign in again."
          : "The server could not confirm your session. Reload to retry.";
        return;
      }
      if (auth.currentUser?.uid !== user.uid) return;
      const { watch_count: count } = await result.json();
      if (auth.currentUser?.uid !== user.uid) return;
      byId("summary").textContent = `${count} saved ${count === 1 ? "watch" : "watches"}`;
      byId("phone").value = "";
      codeForm.reset();
      confirmation = null;
      requestedPhone = null;
      byId("login").hidden = true;
      byId("account").hidden = false;
      status.textContent = "";
      watchlist.connect(() => user.getIdToken(), user.uid);
    } catch (error) {
      if (auth.currentUser?.uid === user.uid) showError(error);
    } finally {
      verificationInFlight = false;
      if (pendingUser && isForeground()) void verifyPendingUser();
    }
  }
  onForeground(() => void verifyPendingUser());
  setButtons();
  window.setInterval(setButtons, 1000);
}

start().catch(() => {
  status.textContent = "Phone sign-in couldn't load. Check your connection and reload the page.";
});
