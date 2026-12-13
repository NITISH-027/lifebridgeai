import assert from "node:assert/strict";
import test from "node:test";
import {
  buildOfflineSurvivalCard,
  buildSmsFallbackUri,
  encodePlusCode,
} from "../lib/edgeProcessor.ts";

test("encodePlusCode produces valid 10-char Open Location Code", () => {
  const code = encodePlusCode(13.0827, 80.2707);
  assert.match(code, /^[23456789CFGHJMPQRVWX]{8}\+[23456789CFGHJMPQRVWX]{2}$/);
});

test("buildSmsFallbackUri stays compact and includes GPS, Plus Code, and kids marker", () => {
  const uri = buildSmsFallbackUri(
    "FLOOD_WATERLOGGING",
    13.0827,
    80.2707,
    "7M5233MC+3R",
    "2 kids trapped in water"
  );
  assert.ok(uri.startsWith("sms:112?body="));
  const decoded = decodeURIComponent(uri.replace("sms:112?body=", ""));
  assert.ok(decoded.length <= 155);
  assert.ok(decoded.includes("GPS:13.0827,80.2707"));
  assert.ok(decoded.includes("KIDS TRAPPED"));
});

test("buildOfflineSurvivalCard classifies flood, road accident, and gas leak", () => {
  const base = {
    id: "OFF-TEST",
    createdAt: "2026-12-13T00:00:00Z",
    exif: { exif_present: false },
    lat: 13.08,
    lng: 80.27,
    accuracyM: 20,
    plusCode: "7M5233MC+3R",
    landmark: "T Nagar",
    deviceHash: "dev-1",
  };

  const flood = buildOfflineSurvivalCard({ ...base, text: "paani near transformer" });
  assert.equal(flood.primary_category, "FLOOD_WATERLOGGING");
  assert.ok(flood.verified_helplines.some((h) => h.phone === "1078"));

  const road = buildOfflineSurvivalCard({ ...base, text: "highway car accident" });
  assert.equal(road.primary_category, "ROAD_ACCIDENT");
  assert.ok(road.verified_helplines.some((h) => h.phone === "108"));

  const gas = buildOfflineSurvivalCard({ ...base, text: "LPG gas cylinder leak" });
  assert.equal(gas.primary_category, "FIRE_GAS_LEAK");
  assert.ok(gas.verified_helplines.some((h) => h.phone === "1906"));
});
