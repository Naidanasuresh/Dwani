import { useEffect, useState } from "react";
import {
  getCloudAccountData,
  getSignedInAccount,
  isCloudAuthConfigured,
  signInWithEmail,
  signOutCloudAccount,
  updateCloudAudioConsent,
} from "../services/cloudApi";

const DISCLOSURE_VERSION = "dwani-cloud-text-processing-v2";

export function CloudAccountSettings({ cloudAiEnabled = false, onConsentChange }) {
  const [account, setAccount] = useState(null);
  const [usage, setUsage] = useState(null);
  const [consent, setConsent] = useState({ accepted: Boolean(cloudAiEnabled) });
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    if (!isCloudAuthConfigured()) return;
    let active = true;
    (async () => {
      let currentAccount;
      try {
        currentAccount = await getSignedInAccount();
      } catch {
        if (active) {
          setAccount(null);
          setUsage(null);
          setConsent({ accepted: false });
        }
        return;
      }

      if (!active) return;
      setAccount(currentAccount);

      try {
        const data = await getCloudAccountData();
        if (!active) return;
        setUsage(data.usage);
        setConsent(data.consent);
        onConsentChange?.(Boolean(data.consent?.accepted));
        setError("");
      } catch (err) {
        if (active) {
          // Keep the authenticated Appwrite session visible when the Dwani API
          // is temporarily unavailable. Authentication and API availability
          // are separate states.
          setError(err.message || "Signed in, but cloud account data is unavailable.");
        }
      }
    })();
    return () => { active = false; };
  }, []);

  const handleSignIn = async (event) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const signedIn = await signInWithEmail(email, password);
      setAccount(signedIn);
      setPassword("");
      const data = await getCloudAccountData();
      setUsage(data.usage);
      setConsent(data.consent);
      onConsentChange?.(Boolean(data.consent?.accepted));
      setNotice(
        data.consent?.accepted
          ? "Signed in. Cloud AI processing consent is active."
          : "Signed in. Your cloud audio consent is currently off.",
      );
    } catch (err) {
      setError(err.message || "Unable to sign in.");
    } finally {
      setBusy(false);
    }
  };

  const handleSignOut = async () => {
    setBusy(true);
    setError("");
    try {
      await signOutCloudAccount();
      setAccount(null);
      setUsage(null);
      setConsent({ accepted: false });
      onConsentChange?.(false);
      setNotice("Signed out of Dwani Cloud.");
    } catch (err) {
      setError(err.message || "Unable to sign out.");
    } finally {
      setBusy(false);
    }
  };

  const handleConsent = async (accepted) => {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const updated = await updateCloudAudioConsent(accepted, DISCLOSURE_VERSION);
      setConsent(updated);
      onConsentChange?.(Boolean(updated?.accepted));
      setNotice(accepted
        ? "Cloud AI processing consent enabled. Audio is not uploaded unless you explicitly choose cloud transcription; transcript text may be sent for cleanup or translation."
        : "Cloud AI processing consent revoked.");
    } catch (err) {
      setError(err.message || "Unable to update privacy consent.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="panel-card" aria-labelledby="cloud-account-title">
      <div className="section-header">
        <div>
          <h2 className="section-title" id="cloud-account-title">Dwani Cloud Account</h2>
          <p className="setting-desc">Sign in to connect this desktop app to your Dwani cloud account.</p>
        </div>
        <span className={account ? "status-chip-success" : "status-chip-muted"}>
          {account ? "Connected" : "Not connected"}
        </span>
      </div>

      {!isCloudAuthConfigured() ? (
        <div className="my-languages-error" role="alert">
          Cloud sign-in is not configured. Add VITE_APPWRITE_PROJECT_ID to apps/windows/.env.local, then restart the app.
        </div>
      ) : !account ? (
        <form className="cloud-auth-form" onSubmit={handleSignIn}>
          <label className="setting-title" htmlFor="dwani-cloud-email">Email</label>
          <input id="dwani-cloud-email" className="control-input" type="email" autoComplete="username" value={email} onChange={(event) => setEmail(event.target.value)} required />
          <label className="setting-title" htmlFor="dwani-cloud-password">Password</label>
          <input id="dwani-cloud-password" className="control-input" type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} required />
          <button className="action-btn" type="submit" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
        </form>
      ) : (
        <>
          <div className="setting-row">
            <div>
              <div className="setting-title">{account.name || account.email}</div>
              <div className="setting-desc">{account.email}</div>
            </div>
            <button className="action-btn" type="button" onClick={handleSignOut} disabled={busy}>Sign out</button>
          </div>

          <div className="setting-row">
            <div>
              <div className="setting-title">Cloud AI processing consent</div>
              <div className="setting-desc">
                If enabled, you authorize Dwani to send recorded audio to cloud transcription when you explicitly choose it, and to send the resulting transcript text to Dwani Cloud AI for cleanup or translation when you use those features. Text tasks are sent only while signed in and consent is active.
              </div>
              <div className="setting-desc">
                Dwani does not save raw audio or transcript text in its Appwrite database. Processing providers may handle submitted content under their own terms and retention settings. Do not enable cloud processing unless you agree.
              </div>
            </div>
            <span className={consent.accepted ? "status-chip-success" : "status-chip-muted"}>
              {consent.accepted ? "Consent on" : "Consent off"}
            </span>
          </div>
          <div className="my-languages-footer">
            <button className="action-btn" type="button" disabled={busy || consent.accepted} onClick={() => handleConsent(true)}>
              I agree — enable cloud AI processing
            </button>
            <button className="secondary-btn" type="button" disabled={busy || !consent.accepted} onClick={() => handleConsent(false)}>
              Revoke consent
            </button>
          </div>
          <div className="setting-row">
            <div>
              <div className="setting-title">Usage this period</div>
              <div className="setting-desc">Metadata-based usage summary from Dwani Cloud.</div>
            </div>
            <div className="setting-desc">
              {usage ? `${usage.requestCount ?? 0} requests · ${usage.audioDurationMs ?? 0} ms audio` : "Unavailable"}
            </div>
          </div>
        </>
      )}
      {error && <div className="my-languages-error" role="alert">{error}</div>}
      {notice && <div className="my-languages-saved" role="status">{notice}</div>}
    </section>
  );
}
