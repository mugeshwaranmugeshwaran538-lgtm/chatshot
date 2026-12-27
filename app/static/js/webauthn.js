/**
 * WebAuthn (Biometric / Windows Hello / Passkey) browser helper.
 */
window.BiometricAuth = (() => {
  function isSupported() {
    return (
      typeof window.PublicKeyCredential !== "undefined" &&
      typeof navigator.credentials !== "undefined"
    );
  }

  function base64UrlToBuffer(base64url) {
    const padding = "=".repeat((4 - (base64url.length % 4)) % 4);
    const base64 = (base64url + padding).replace(/-/g, "+").replace(/_/g, "/");
    const raw = window.atob(base64);
    const bytes = new Uint8Array(raw.length);
    for (let i = 0; i < raw.length; i++) {
      bytes[i] = raw.charCodeAt(i);
    }
    return bytes.buffer;
  }

  function bufferToBase64Url(buffer) {
    const bytes = new Uint8Array(buffer);
    let str = "";
    for (const byte of bytes) {
      str += String.fromCharCode(byte);
    }
    return window
      .btoa(str)
      .replace(/\+/g, "-")
      .replace(/\//g, "_")
      .replace(/=+$/, "");
  }

  async function registerPasskey() {
    if (!isSupported()) {
      throw new Error("WebAuthn biometric authentication is not supported on this browser.");
    }
    const options = await window.ApiClient.post("/api/auth/webauthn/register/options", {});
    const publicKey = {
      ...options,
      challenge: base64UrlToBuffer(options.challenge),
      user: {
        ...options.user,
        id: base64UrlToBuffer(options.user.id),
      },
      excludeCredentials: (options.excludeCredentials || []).map((c) => ({
        ...c,
        id: base64UrlToBuffer(c.id),
      })),
    };

    const credential = await navigator.credentials.create({ publicKey });
    const payload = {
      id: credential.id,
      rawId: bufferToBase64Url(credential.rawId),
      type: credential.type,
      response: {
        attestationObject: bufferToBase64Url(credential.response.attestationObject),
        clientDataJSON: bufferToBase64Url(credential.response.clientDataJSON),
        transports: credential.response.getTransports
          ? credential.response.getTransports()
          : [],
      },
    };
    return window.ApiClient.post("/api/auth/webauthn/register/verify", payload);
  }

  async function authenticate(username = "") {
    if (!isSupported()) {
      throw new Error("WebAuthn biometric authentication is not supported on this browser.");
    }
    const options = await window.ApiClient.post(
      "/api/auth/webauthn/authenticate/options",
      username ? { username } : {}
    );
    const publicKey = {
      ...options,
      challenge: base64UrlToBuffer(options.challenge),
      allowCredentials: (options.allowCredentials || []).map((c) => ({
        ...c,
        id: base64UrlToBuffer(c.id),
      })),
    };

    const assertion = await navigator.credentials.get({ publicKey });
    const payload = {
      id: assertion.id,
      rawId: bufferToBase64Url(assertion.rawId),
      type: assertion.type,
      response: {
        authenticatorData: bufferToBase64Url(assertion.response.authenticatorData),
        clientDataJSON: bufferToBase64Url(assertion.response.clientDataJSON),
        signature: bufferToBase64Url(assertion.response.signature),
        userHandle: assertion.response.userHandle
          ? bufferToBase64Url(assertion.response.userHandle)
          : null,
      },
    };
    return window.ApiClient.post("/api/auth/webauthn/authenticate/verify", payload);
  }

  return {
    isSupported,
    registerPasskey,
    authenticate,
  };
})();
