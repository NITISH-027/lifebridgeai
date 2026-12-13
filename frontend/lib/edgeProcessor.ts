import exifr from "exifr";
import { openDB } from "idb";
import type { ExifMetadata, TriageResponse, VictimView } from "./types";

const DB_NAME = "lifebridge-offline";
const STORE_NAME = "pending_reports";
const OLC_ALPHABET = "23456789CFGHJMPQRVWX";
const MAX_IMAGE_EDGE_PX = 1024;
const MAX_WEBP_BYTES = 90 * 1024;
const INITIAL_WEBP_QUALITY = 0.72;
const MIN_WEBP_QUALITY = 0.35;
const WEBP_QUALITY_STEP = 0.12;
const TRIAGE_TIMEOUT_MS = 90000;
const MAX_SMS_BODY_CHARS = 155;

interface OfflineCategoryRule {
  pattern: RegExp;
  category: string;
  doNotDo: string[];
  helpline: VictimView["verified_helplines"][number];
}

const UNIVERSAL_ERSS_HELPLINE: VictimView["verified_helplines"][number] = {
  id: "erss-112",
  name: "Pan-India Emergency (ERSS)",
  category_tags: ["UNIVERSAL"],
  state: "ALL",
  district: "ALL",
  phone: "112",
  sms_supported: true,
  is_24x7: true,
  verified_source: "Government of India",
};

const OFFLINE_CATEGORY_RULES: OfflineCategoryRule[] = [
  {
    pattern: /flood|water|baadh|paani|transformer|bijli/i,
    category: "FLOOD_WATERLOGGING",
    doNotDo: [
      "Do NOT wade into standing water near poles, transformers, or submerged cables.",
      "Do NOT drive through moving water.",
    ],
    helpline: {
      id: "ndma-1078",
      name: "NDMA Disaster Helpline",
      category_tags: ["FLOOD_WATERLOGGING"],
      state: "ALL",
      district: "ALL",
      phone: "1078",
      sms_supported: false,
      is_24x7: true,
      verified_source: "NDMA",
    },
  },
  {
    pattern: /accident|crash|highway|helmet/i,
    category: "ROAD_ACCIDENT",
    doNotDo: [
      "Do NOT remove the victim's helmet or move them unless the vehicle is on fire.",
      "Do NOT give water to an unconscious person.",
    ],
    helpline: {
      id: "amb-108",
      name: "Emergency Ambulance",
      category_tags: ["ROAD_ACCIDENT"],
      state: "ALL",
      district: "ALL",
      phone: "108",
      sms_supported: false,
      is_24x7: true,
      verified_source: "NHM",
    },
  },
  {
    pattern: /gas|lpg|cylinder|fire|aag/i,
    category: "FIRE_GAS_LEAK",
    doNotDo: [
      "Do NOT operate light switches, fans, or create lighter sparks.",
      "Open doors/windows and move upwind immediately.",
    ],
    helpline: {
      id: "lpg-1906",
      name: "LPG Gas Leak Emergency",
      category_tags: ["FIRE_GAS_LEAK"],
      state: "ALL",
      district: "ALL",
      phone: "1906",
      sms_supported: false,
      is_24x7: true,
      verified_source: "MoPNG",
    },
  },
];

export interface PendingReport {
  id: string;
  createdAt: string;
  text: string;
  imageWebp?: Blob | null;
  audioBlob?: Blob | null;
  exif: ExifMetadata;
  lat: number | null;
  lng: number | null;
  accuracyM: number | null;
  plusCode: string | null;
  landmark: string;
  deviceHash: string;
}

/**
 * Extract EXIF DateTimeOriginal, GPS, and Make/Model BEFORE image compression.
 */
export async function extractExif(file: File): Promise<ExifMetadata> {
  try {
    const parsed = await exifr.parse(file, {
      pick: ["DateTimeOriginal", "Make", "Model", "latitude", "longitude"],
      gps: true,
    });
    if (!parsed) {
      return { exif_present: false };
    }
    const dto =
      parsed.DateTimeOriginal instanceof Date
        ? parsed.DateTimeOriginal.toISOString()
        : null;
    const makeModel = [parsed.Make, parsed.Model].filter(Boolean).join(" ").trim() || null;
    const hasUseful = Boolean(dto || makeModel || (parsed.latitude && parsed.longitude));
    return {
      exif_present: hasUseful,
      date_time_original: dto,
      gps_lat: typeof parsed.latitude === "number" ? parsed.latitude : null,
      gps_lng: typeof parsed.longitude === "number" ? parsed.longitude : null,
      device_make_model: makeModel,
    };
  } catch {
    return { exif_present: false };
  }
}

/**
 * Downscale image to max 1024px longest edge on offscreen Canvas and export ~60-90 KB WebP.
 */
export async function compressImageToWebP(file: File): Promise<Blob> {
  const bitmap = await createImageBitmap(file);
  const scale = Math.min(1, MAX_IMAGE_EDGE_PX / Math.max(bitmap.width, bitmap.height));
  const width = Math.max(1, Math.round(bitmap.width * scale));
  const height = Math.max(1, Math.round(bitmap.height * scale));

  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext("2d");
  if (!ctx) {
    bitmap.close();
    throw new Error("Canvas 2D context unavailable");
  }
  ctx.drawImage(bitmap, 0, 0, width, height);
  bitmap.close();

  let quality = INITIAL_WEBP_QUALITY;
  let blob = await canvasToBlob(canvas, quality);
  while (blob.size > MAX_WEBP_BYTES && quality > MIN_WEBP_QUALITY) {
    quality -= WEBP_QUALITY_STEP;
    blob = await canvasToBlob(canvas, quality);
  }
  return blob;
}

function canvasToBlob(canvas: HTMLCanvasElement, quality: number): Promise<Blob> {
  return new Promise((resolve, reject) => {
    canvas.toBlob(
      (b) => (b ? resolve(b) : reject(new Error("WebP export failed"))),
      "image/webp",
      quality
    );
  });
}

/**
 * Pure-TS Open Location Code (Plus Code) 10-character encoder for offline GPS use.
 */
export function encodePlusCode(lat: number, lng: number): string {
  const clampedLat = Math.min(90 - 1e-6, Math.max(-90, lat)) + 90;
  const clampedLng = ((((lng + 180) % 360) + 360) % 360);

  let latVal = Math.floor(clampedLat * 8000);
  let lngVal = Math.floor(clampedLng * 8000);

  const digits: string[] = new Array(10);
  for (let i = 4; i >= 0; i--) {
    const latDigit = latVal % 20;
    const lngDigit = lngVal % 20;
    digits[i * 2] = OLC_ALPHABET[latDigit];
    digits[i * 2 + 1] = OLC_ALPHABET[lngDigit];
    latVal = Math.floor(latVal / 20);
    lngVal = Math.floor(lngVal / 20);
  }
  return `${digits.slice(0, 8).join("")}+${digits.slice(8, 10).join("")}`;
}

export function getOrCreateDeviceHash(): string {
  if (typeof window === "undefined") return "ssr-device";
  const key = "lifebridge_device_hash";
  let val = window.localStorage.getItem(key);
  if (!val) {
    val = `dev-${Math.random().toString(36).slice(2, 10)}-${Date.now().toString(36)}`;
    window.localStorage.setItem(key, val);
  }
  return val;
}

async function getOfflineDb() {
  return openDB(DB_NAME, 1, {
    upgrade(db) {
      if (!db.objectStoreNames.contains(STORE_NAME)) {
        db.createObjectStore(STORE_NAME, { keyPath: "id" });
      }
    },
  });
}

export async function queuePendingReport(report: PendingReport): Promise<void> {
  const db = await getOfflineDb();
  await db.put(STORE_NAME, report);
}

export async function getPendingReportCount(): Promise<number> {
  const db = await getOfflineDb();
  return db.count(STORE_NAME);
}

export async function flushPendingReports(apiBase: string): Promise<number> {
  const db = await getOfflineDb();
  const all: PendingReport[] = await db.getAll(STORE_NAME);
  let synced = 0;

  for (const item of all) {
    try {
      const form = buildMultipartForm(item);
      const res = await fetch(`${apiBase}/api/v1/triage`, {
        method: "POST",
        body: form,
      });
      if (res.ok) {
        await db.delete(STORE_NAME, item.id);
        synced += 1;
      }
    } catch {
      break;
    }
  }
  return synced;
}

function buildMultipartForm(report: PendingReport): FormData {
  const form = new FormData();
  if (report.text) form.append("text", report.text);
  if (report.imageWebp) form.append("image_webp", report.imageWebp, "evidence.webp");
  if (report.audioBlob) form.append("audio", report.audioBlob, "voice.webm");
  form.append("exif_json", JSON.stringify(report.exif));
  if (report.lat !== null) form.append("lat", String(report.lat));
  if (report.lng !== null) form.append("lng", String(report.lng));
  if (report.accuracyM !== null) form.append("accuracy_m", String(report.accuracyM));
  if (report.plusCode) form.append("plus_code", report.plusCode);
  if (report.landmark) form.append("landmark", report.landmark);
  form.append("device_hash", report.deviceHash);
  return form;
}

export function buildSmsFallbackUri(
  category: string,
  lat: number | null,
  lng: number | null,
  plusCode: string | null,
  text: string
): string {
  const shortCat = category.split("_")[0];
  const gpsPart = lat !== null && lng !== null ? `GPS:${lat.toFixed(4)},${lng.toFixed(4)}` : "GPS:NONE";
  const plPart = plusCode ? `PL:${plusCode}` : "";
  const kids = /kid|child|bacche/i.test(text) ? "KIDS TRAPPED" : "";
  const body = ["SOS LIFEBRIDGE", shortCat, gpsPart, plPart, kids]
    .filter(Boolean)
    .join(" ")
    .slice(0, MAX_SMS_BODY_CHARS);
  return `sms:112?body=${encodeURIComponent(body)}`;
}

function resolveOfflineGuidance(lowerText: string): {
  category: string;
  doNotDo: string[];
  helplines: VictimView["verified_helplines"];
} {
  const matched = OFFLINE_CATEGORY_RULES.find((rule) => rule.pattern.test(lowerText));
  if (matched) {
    return {
      category: matched.category,
      doNotDo: matched.doNotDo,
      helplines: [matched.helpline, UNIVERSAL_ERSS_HELPLINE],
    };
  }
  return {
    category: "OTHER",
    doNotDo: ["Do NOT approach downed wires, unstable structures, or fast-moving water."],
    helplines: [UNIVERSAL_ERSS_HELPLINE],
  };
}

/**
 * Local EN/HI/Hinglish keyword dictionary for instant offline survival guidance.
 */
export function buildOfflineSurvivalCard(report: PendingReport): VictimView {
  const { category, doNotDo, helplines } = resolveOfflineGuidance(report.text.toLowerCase());

  return {
    incident_id: report.id,
    primary_category: category,
    final_severity: "HIGH",
    summary_en: "Offline Survival Mode: Report queued locally and ready to sync. Use 112 SMS/Call now.",
    summary_hi: "ऑफ़लाइन सुरक्षा मोड: रिपोर्ट सुरक्षित रूप से सहेजी गई है। तुरंत 112 पर कॉल या SMS करें।",
    immediate_steps: [
      {
        step_en: "Move to a safe, visible location away from immediate hazards.",
        step_hi: "खतरे से दूर किसी सुरक्षित और दिखाई देने वाले स्थान पर जाएं।",
      },
      {
        step_en: "Tap 'Send 112 SOS SMS' below if mobile data is unavailable.",
        step_hi: "यदि इंटरनेट नहीं है तो नीचे 'Send 112 SOS SMS' पर टैप करें।",
      },
    ],
    do_not_do: doNotDo,
    missing_critical_slots: [],
    verified_helplines: helplines,
    sms_fallback_uri: buildSmsFallbackUri(
      category,
      report.lat,
      report.lng,
      report.plusCode,
      report.text
    ),
  };
}

/**
 * Submit report with 8-second timeout; automatically degrades to IndexedDB + offline card.
 */
export async function submitReportWithFallback(
  report: PendingReport,
  apiBase: string
): Promise<{ mode: "online"; response: TriageResponse } | { mode: "offline"; offlineCard: VictimView }> {
  if (typeof navigator !== "undefined" && !navigator.onLine) {
    await queuePendingReport(report);
    return { mode: "offline", offlineCard: buildOfflineSurvivalCard(report) };
  }

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), TRIAGE_TIMEOUT_MS);

  try {
    const res = await fetch(`${apiBase}/api/v1/triage`, {
      method: "POST",
      body: buildMultipartForm(report),
      signal: controller.signal,
    });
    clearTimeout(timer);
    if (!res.ok) {
      throw new Error(`HTTP ${res.status}`);
    }
    const data: TriageResponse = await res.json();
    return { mode: "online", response: data };
  } catch (err) {
    clearTimeout(timer);
    console.warn("LIFEBridge online triage failed, queuing offline:", err);
    await queuePendingReport(report);
    return { mode: "offline", offlineCard: buildOfflineSurvivalCard(report) };
  }
}
