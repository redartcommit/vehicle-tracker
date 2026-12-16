// Sign-in with Amazon Cognito: the OAuth authorization code flow with PKCE.
//
// 1. Sign in sends you to Cognito's sign-in page. Your password is typed there, never here.
// 2. Cognito sends you back with a one-time code in the address.
// 3. The page trades that code for tokens. PKCE proves the trade comes from the same browser that started step 1:
//    the page made a random secret (the verifier), sent only its SHA-256 hash with step 1, and shows the secret now.
// Neither value below is a secret: a web page can't keep one, which is exactly why PKCE exists.

import { store } from "./config.js";

const LOGIN = "https://sammy-telematics.auth.us-east-1.amazoncognito.com",
  CLIENT_ID = "28ejbon9d2nm0pl4o1jare63n8";
const REDIRECT = location.origin + "/"; // must match a callback URL on the Cognito app client
const b64url = (bytes) =>
  btoa(String.fromCharCode(...new Uint8Array(bytes)))
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");
export const randomText = () => b64url(crypto.getRandomValues(new Uint8Array(32)));
export const Auth = {
  access: "",
  expires: 0,
  email: "",
  renewing: null,
  refresh: store.get("refresh", ""), // lets you stay signed in for 30 days without the password
  get signedIn() {
    return !!(this.access || this.refresh);
  },
  async signIn() {
    const verifier = randomText(),
      state = randomText();
    sessionStorage.setItem("vt.pkce", JSON.stringify({ verifier, state }));
    const challenge = b64url(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier)));
    location.assign(
      LOGIN +
        "/oauth2/authorize?" +
        new URLSearchParams({
          response_type: "code",
          client_id: CLIENT_ID,
          redirect_uri: REDIRECT,
          scope: "openid email profile",
          state,
          code_challenge: challenge,
          code_challenge_method: "S256",
        }),
    );
  },
  // Back from Cognito with ?code=...&state=... : trade the code for tokens. Returns true if this was a sign-in return.
  async finishSignIn() {
    const back = new URLSearchParams(location.search),
      code = back.get("code");
    if (!code && !back.get("error")) return false;
    window.history.replaceState(null, "", location.pathname); // the code works once: wipe it from the address bar
    let saved = {};
    try {
      saved = JSON.parse(sessionStorage.getItem("vt.pkce") || "{}");
      sessionStorage.removeItem("vt.pkce");
    } catch {}
    if (!code || !saved.state || back.get("state") !== saved.state) throw new Error("Sign-in was cancelled or didn't start here.");
    await this.token({ grant_type: "authorization_code", code, redirect_uri: REDIRECT, code_verifier: saved.verifier });
    return true;
  },
  async token(fields) {
    const r = await fetch(LOGIN + "/oauth2/token", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({ client_id: CLIENT_ID, ...fields }),
    });
    if (!r.ok) {
      const e = new Error("Sign-in failed");
      e.status = r.status;
      throw e;
    }
    const t = await r.json();
    this.access = t.access_token;
    this.expires = Date.now() + t.expires_in * 1000;
    if (t.refresh_token) {
      this.refresh = t.refresh_token;
      store.set("refresh", this.refresh);
    }
    if (t.id_token) {
      try {
        this.email = JSON.parse(atob(t.id_token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/"))).email || "";
        store.set("email", this.email);
      } catch {}
    }
  },
  // A fresh access token for the next API call. They last an hour, so swap in a new one a minute before the end.
  async fresh() {
    if (this.access && Date.now() < this.expires - 60000) return this.access;
    if (!this.refresh) return "";
    this.renewing ||= this.token({ grant_type: "refresh_token", refresh_token: this.refresh }) // one renewal, shared by every caller waiting on it
      .catch((e) => {
        if (e.status) this.forget();
        else throw e;
      }) // refused: signed out. No network: try again later
      .finally(() => {
        this.renewing = null;
      });
    await this.renewing;
    return this.access;
  },
  forget() {
    this.access = "";
    this.expires = 0;
    this.refresh = "";
    this.email = "";
    store.set("refresh", "");
    store.set("email", "");
  },
  signOut() {
    this.forget();
    location.assign(LOGIN + "/logout?" + new URLSearchParams({ client_id: CLIENT_ID, logout_uri: REDIRECT }));
  },
};
Auth.email = store.get("email", "");
