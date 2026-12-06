import { test } from "node:test";
import assert from "node:assert/strict";
import { mergeSegments, holdingText, sparkHeights, formatReal, formatRaceTime, ordinal, pendingSeconds } from "../model.mjs";
import { controllerSvg } from "../controller.mjs";
import { kartHtml } from "../render.mjs";

const twelve = (a, b) => [...Array(6)].map(() => a).concat([...Array(6)].map(() => b));

test("merge", () => assert.deepEqual(mergeSegments(twelve(["left", "accel"], ["accel", "hop", "right"])).map(s => [s.start, s.length, s.label]),
  [[0, 6, "← + ACCEL"], [6, 6, "→ + ACCEL + HOP"]]));
test("idle", () => assert.equal(mergeSegments(Array(12).fill([]))[0].label, "nothing"));
test("holding", () => { assert.equal(holdingText(["accel", "left"]), "← + ACCEL"); assert.equal(holdingText([]), "(nothing)"); assert.equal(holdingText(["item"]), "ITEM"); });
test("steering alone and aiming", () => { assert.equal(holdingText(["left"]), "← steer"); assert.equal(holdingText(["down"]), "↓ aim"); assert.equal(holdingText(["brake", "up"]), "↑ + BRAKE"); });
test("spark cap", () => assert.deepEqual(sparkHeights([3, 6, 12]), [0.5, 1, 1]));
test("clocks", () => { assert.equal(formatReal(33), "0:33"); assert.equal(formatReal(3725), "1:02:05"); });
test("race time as the game shows it", () => { assert.equal(formatRaceTime(4467), "0'44\"67"); assert.equal(formatRaceTime(6105), "1'01\"05"); assert.equal(formatRaceTime(null), "—"); });
test("ordinals", () => { assert.equal(ordinal(1), "1st"); assert.equal(ordinal(2), "2nd"); assert.equal(ordinal(null), "—"); });
test("controller lights", () => {
  const s = controllerSvg("#e8423a", ["left", "accel"]);
  assert.match(s, /data-btn="left"[^>]*fill="#e8423a"/);
  assert.match(s, /data-btn="B"[^>]*fill="#e8423a"/);
  assert.doesNotMatch(s, /data-btn="Y"[^>]*fill="#e8423a"/);
});

test("merge keeps button order and labels steering", () => {
  const segs = mergeSegments([["left"], ["left"], ["accel", "right"], ["right", "accel"], []]);
  assert.deepEqual(segs.map(s => [s.start, s.length, s.label]), [[0, 2, "← steer"], [2, 2, "→ + ACCEL"], [4, 1, "nothing"]]);
  assert.deepEqual(segs[1].buttons, ["right", "accel"]);
});
test("merge of an empty plan", () => assert.deepEqual(mergeSegments([]), []));
test("holding orders like the pad", () => assert.equal(holdingText(["hop", "accel", "right"]), "→ + ACCEL + HOP"));
test("spark custom cap", () => assert.deepEqual(sparkHeights([1, 0, -1], 2), [0.5, 0, 0]));
test("clock rounding", () => { assert.equal(formatReal(0), "0:00"); assert.equal(formatReal(59.9), "0:59"); });
test("pending seconds", () => { assert.equal(pendingSeconds(1000, 4200), 3.2); assert.equal(pendingSeconds(5000, 4000), 0); });
test("controller is the SMK mapping", () => {
  const s = controllerSvg("#3fbf4f", ["brake", "up", "item", "hop"]);
  for (const b of ["Y", "up", "A", "R"]) assert.match(s, new RegExp(`data-btn="${b}"[^>]*fill="#3fbf4f"`));
  for (const b of ["B", "X", "L", "down", "left", "right"]) assert.doesNotMatch(s, new RegExp(`data-btn="${b}"[^>]*fill="#3fbf4f"`));
  assert.match(s, /data-btn="Y"[^>]*class="btn on"/);
  for (const t of [">ACCEL<", ">BRAKE<", ">ITEM<", "R · HOP"]) assert.ok(s.includes(t), t);
  for (const t of ["BLOCK", "PUNCH", "KICK"]) assert.ok(!s.includes(t), t);
});

test("battle kart card shows balloons, not laps", () => {
  const p = { driver_label: "MARIO", ai: "CLAUDE" };
  const k = { lap: null, place: null, coins: null, item: "red_shell", balloons: 2, finished: false };
  const s = kartHtml(p, k, { laps_total: null });
  assert.equal((s.match(/<i class="on">/g) || []).length, 2);
  assert.equal((s.match(/<i>/g) || []).length, 1);
  assert.ok(s.includes("RED SHELL") && s.includes("balloons") && !s.includes(">lap<"));
});
