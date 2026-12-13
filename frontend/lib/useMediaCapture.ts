"use client";

import { useEffect, useRef, useState } from "react";
import { compressImageToWebP, encodePlusCode, extractExif } from "./edgeProcessor";
import type { ExifMetadata } from "./types";

const GEOLOCATION_TIMEOUT_MS = 6000;

export function useMediaCapture(onStatus: (msg: string) => void) {
  const [lat, setLat] = useState<number | null>(null);
  const [lng, setLng] = useState<number | null>(null);
  const [accuracyM, setAccuracyM] = useState<number | null>(null);
  const [plusCode, setPlusCode] = useState<string | null>(null);
  const [exif, setExif] = useState<ExifMetadata>({ exif_present: false });
  const [imageWebp, setImageWebp] = useState<Blob | null>(null);
  const [photoPreviewUrl, setPhotoPreviewUrl] = useState<string | null>(null);
  const [imageStats, setImageStats] = useState<string | null>(null);
  const [audioBlob, setAudioBlob] = useState<Blob | null>(null);
  const [recording, setRecording] = useState(false);

  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);

  useEffect(() => {
    return () => {
      if (photoPreviewUrl) URL.revokeObjectURL(photoPreviewUrl);
    };
  }, [photoPreviewUrl]);

  function captureGps() {
    if (!navigator.geolocation) return;
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const la = pos.coords.latitude;
        const ln = pos.coords.longitude;
        const code = encodePlusCode(la, ln);
        setLat(la);
        setLng(ln);
        setAccuracyM(pos.coords.accuracy);
        setPlusCode(code);
        onStatus(`GPS locked at Plus Code ${code}.`);
      },
      () => onStatus("Unable to access GPS. Enter landmark manually."),
      { enableHighAccuracy: true, timeout: GEOLOCATION_TIMEOUT_MS }
    );
  }

  async function handlePhotoChange(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    const parsedExif = await extractExif(file);
    setExif(parsedExif);
    const compressed = await compressImageToWebP(file);
    setImageWebp(compressed);
    if (photoPreviewUrl) URL.revokeObjectURL(photoPreviewUrl);
    setPhotoPreviewUrl(URL.createObjectURL(compressed));
    setImageStats(
      `${(file.size / 1024).toFixed(0)} KB -> ${(compressed.size / 1024).toFixed(1)} KB WebP (EXIF: ${
        parsedExif.exif_present ? "Yes" : "No"
      })`
    );
  }

  async function toggleVoiceRecording() {
    if (recording && recorderRef.current) {
      recorderRef.current.stop();
      setRecording(false);
      return;
    }
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const mimeType = MediaRecorder.isTypeSupported("audio/webm") ? "audio/webm" : "audio/ogg";
    const rec = new MediaRecorder(stream, { mimeType });
    chunksRef.current = [];
    rec.ondataavailable = (ev) => {
      if (ev.data.size > 0) chunksRef.current.push(ev.data);
    };
    rec.onstop = () => {
      setAudioBlob(new Blob(chunksRef.current, { type: mimeType }));
      stream.getTracks().forEach((t) => t.stop());
    };
    recorderRef.current = rec;
    rec.start();
    setRecording(true);
  }

  return {
    lat,
    lng,
    accuracyM,
    plusCode,
    exif,
    imageWebp,
    photoPreviewUrl,
    imageStats,
    audioBlob,
    recording,
    captureGps,
    handlePhotoChange,
    toggleVoiceRecording,
  };
}
