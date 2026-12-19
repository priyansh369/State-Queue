import { useCallback, useEffect, useRef, useState } from "react";
import toast from "react-hot-toast";
import QRCode from "qrcode";
import Icon, { BrandMark } from "../../components/common/Icon";
import LoadingSpinner from "../../components/common/LoadingSpinner";
import api from "../../utils/api";

const REFRESH_MS = 5 * 60 * 1000; // picks up the new code soon after midnight

export default function CheckInQrPage() {
  const [poster, setPoster] = useState(null);
  const [svg, setSvg] = useState("");
  const posterRef = useRef(null);

  const load = useCallback(async () => {
    try {
      const { data } = await api.get("/check-in/poster");
      const url = `${window.location.origin}${data.path}`;
      const markup = await QRCode.toString(url, {
        type: "svg",
        margin: 1,
        errorCorrectionLevel: "M",
        color: { dark: "#10201d", light: "#ffffff" },
      });
      setPoster({ ...data, url });
      setSvg(markup);
    } catch (error) {
      toast.error(error?.response?.data?.error?.message || "Couldn't load today's check-in code");
    }
  }, []);

  useEffect(() => {
    load();
    const timer = setInterval(load, REFRESH_MS);
    return () => clearInterval(timer);
  }, [load]);

  const print = () => {
    document.body.classList.add("printing-poster");
    const done = () => document.body.classList.remove("printing-poster");
    window.addEventListener("afterprint", done, { once: true });
    setTimeout(() => window.print(), 50);
  };

  const fullScreen = () => posterRef.current?.requestFullscreen?.();

  const copyLink = async () => {
    try {
      await navigator.clipboard.writeText(poster.url);
      toast.success("Link copied");
    } catch {
      toast.error("Couldn't copy the link");
    }
  };

  return (
    <div className="panel">
      <div className="row-between">
        <h2>Check-in QR</h2>
        <div className="row-actions">
          <button type="button" className="secondary-btn" onClick={fullScreen} disabled={!poster}>
            <Icon name="screen" size={16} /> Show full screen
          </button>
          <button type="button" className="primary-btn" onClick={print} disabled={!poster}>
            <Icon name="printer" size={16} /> Print poster
          </button>
        </div>
      </div>
      <p className="page-intro">
        Put this at the entrance. Patients who booked online scan it with their phone, and the doctor sees they've
        arrived. The code changes every day, so print a fresh poster each morning, or leave this page open full screen
        on an entrance display and it updates by itself.
      </p>

      {!poster ? (
        <LoadingSpinner label="Loading today's code..." />
      ) : (
        <>
          <div className="check-in-poster print-target" ref={posterRef}>
            <div className="poster-brand">
              <BrandMark size={40} />
              <span>State Queue</span>
            </div>
            <h3 className="poster-title">Booked online? Check in here</h3>
            <div className="poster-qr" dangerouslySetInnerHTML={{ __html: svg }} aria-label="Check-in QR code" role="img" />
            <ol className="poster-steps">
              <li>Open your phone's camera and point it at the code</li>
              <li>Tap the link and sign in to your State Queue account</li>
              <li>Take a seat. The doctor can see you've arrived</li>
            </ol>
            <p className="poster-valid">Valid {poster.valid_label}</p>
          </div>
          <p className="check-in-link">
            Link in this code: <code>{poster.url}</code>{" "}
            <button type="button" className="link-btn" onClick={copyLink}>
              Copy
            </button>
          </p>
        </>
      )}
    </div>
  );
}
