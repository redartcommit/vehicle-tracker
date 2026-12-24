// Sign-in with Amazon Cognito: the OAuth authorization code flow with PKCE.
//
// 1. Sign in sends you to Cognito's sign-in page. Your password is typed there, never here.
// 2. Cognito sends you back with a one-time code in the address.
// 3. The page trades that code for tokens. PKCE proves the trade comes from the same browser that started step 1:
//    the page made a random secret (the verifier), sent only its SHA-256 hash with step 1, and shows the secret now.
// Neither value below is a secret: a web page can't keep one, which is exactly why PKCE exists.

import { browserStorage } from "../config.js";

const COGNITO = "https://sammy-telematics.auth.us-east-1.amazoncognito.com";
const CLIENT_ID = "28ejbon9d2nm0pl4o1jare63n8";
const RETURN_ADDRESS = location.origin + "/"; // must match a callback URL on the Cognito app client
const RENEW_BEFORE_END_MS = 60000;

const toBase64Url = (bytes) =>
  btoa(String.fromCharCode(...new Uint8Array(bytes)))
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");
export const randomText = () => toBase64Url(crypto.getRandomValues(new Uint8Array(32)));

function emailInToken(idToken) {
  const facts = idToken.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
  return JSON.parse(atob(facts)).email || "";
}

export const Account = {
  email: browserStorage.get("email", ""),
  access: "", // the pass the API checks
  accessEndsAt: 0,
  refresh: browserStorage.get("refresh", ""), // lets you stay signed in for 30 days without the password
  renewing: null,
  get signedIn() {
    return !!(this.access || this.refresh);
  },
  async signIn() {
    const verifier = randomText();
    const state = randomText();
    sessionStorage.setItem("vt.pkce", JSON.stringify({ verifier, state }));
    const challenge = toBase64Url(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier)));
    location.assign(
      COGNITO +
        "/oauth2/authorize?" +
        new URLSearchParams({
          response_type: "code",
          client_id: CLIENT_ID,
          redirect_uri: RETURN_ADDRESS,
          scope: "openid email profile",
          state,
          code_challenge: challenge,
          code_challenge_method: "S256",
        }),
    );
  },
  // Back from Cognito with ?code=...&state=... : trade the code for tokens. Returns true if this was a sign-in return.
  async finishSignIn() {
    const answer = new URLSearchParams(location.search);
    const code = answer.get("code");
    if (!code && !answer.get("error")) return false;
    window.history.replaceState(null, "", location.pathname); // the code works once: wipe it from the address bar
    let started = {};
    try {
      started = JSON.parse(sessionStorage.getItem("vt.pkce") || "{}");
      sessionStorage.removeItem("vt.pkce");
    } catch {}
    if (!code || !started.state || answer.get("state") !== started.state) throw new Error("Sign-in was cancelled or didn't start here.");
    await this.getTokens({ grant_type: "authorization_code", code, redirect_uri: RETURN_ADDRESS, code_verifier: started.verifier });
    return true;
  },
  async getTokens(proof) {
    const response = await fetch(COGNITO + "/oauth2/token", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({ client_id: CLIENT_ID, ...proof }),
    });
    if (!response.ok) {
      const error = new Error("Sign-in failed");
      error.status = response.status;
      throw error;
    }
    const tokens = await response.json();
    this.access = tokens.access_token;
    this.accessEndsAt = Date.now() + tokens.expires_in * 1000;
    if (tokens.refresh_token) {
      this.refresh = tokens.refresh_token;
      browserStorage.set("refresh", this.refresh);
    }
    if (tokens.id_token) {
      try {
        this.email = emailInToken(tokens.id_token);
        browserStorage.set("email", this.email);
      } catch {}
    }
  },
  // A working access token for the next API call, or "" when signed out. They last an hour, so this swaps in a new one just before the end.
  async accessToken() {
    if (this.access && Date.now() < this.accessEndsAt - RENEW_BEFORE_END_MS) return this.access;
    if (!this.refresh) return "";
    this.renewing ||= this.getTokens({ grant_type: "refresh_token", refresh_token: this.refresh }) // one renewal, shared by every caller waiting on it
      .catch((error) => {
        const wasRefused = !!error.status;
        if (wasRefused) this.forget();
        else throw error; // no network: try again later
      })
      .finally(() => {
        this.renewing = null;
      });
    await this.renewing;
    return this.access;
  },
  forget() {
    this.access = "";
    this.accessEndsAt = 0;
    this.refresh = "";
    this.email = "";
    browserStorage.set("refresh", "");
    browserStorage.set("email", "");
  },
  signOut() {
    this.forget();
    location.assign(COGNITO + "/logout?" + new URLSearchParams({ client_id: CLIENT_ID, logout_uri: RETURN_ADDRESS }));
  },
};
