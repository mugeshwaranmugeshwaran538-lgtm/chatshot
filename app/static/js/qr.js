/**
 * Camera & Image UPI QR Code Scanner helper (never auto-executes payments).
 */
window.QrScannerModule = (() => {
  let html5Qr = null;
  let scanning = false;

  async function startCamera(elementId, onDecoded, onError) {
    if (typeof window.Html5Qrcode === "undefined") {
      onError(
        new Error(
          "QR Scanner library failed to load. Check internet connection or paste the UPI URI below."
        )
      );
      return;
    }
    if (scanning) return;

    html5Qr = new window.Html5Qrcode(elementId);
    scanning = true;
    try {
      await html5Qr.start(
        { facingMode: "environment" },
        { fps: 10, qrbox: { width: 240, height: 240 } },
        async (decodedText) => {
          await stopCamera();
          onDecoded(decodedText);
        },
        () => {}
      );
    } catch (err) {
      scanning = false;
      onError(err);
    }
  }

  async function stopCamera() {
    if (html5Qr && scanning) {
      try {
        await html5Qr.stop();
        await html5Qr.clear();
      } catch (_) {}
    }
    scanning = false;
  }

  async function scanFile(elementId, file) {
    if (typeof window.Html5Qrcode === "undefined") {
      throw new Error("QR Scanner library not available.");
    }
    await stopCamera();
    const scanner = new window.Html5Qrcode(elementId);
    return scanner.scanFile(file, true);
  }

  return {
    startCamera,
    stopCamera,
    scanFile,
    isScanning: () => scanning,
  };
})();
