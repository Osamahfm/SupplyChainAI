"use strict";

const {test} = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const {spawnSync} = require("node:child_process");

test("the frozen baseline includes settings, graphs, and the full matched trial export", () => {
  const report=fs.readFileSync(path.join(__dirname,"web","reports","withdrawal-baseline-2027-01-01.html"),"utf8");
  assert.match(report,/2027-01-01/);
  assert.match(report,/Development seed 211/);
  assert.match(report,/Holdout seed 487/);
  assert.match(report,/40% \/ 35% \/ 25%/);
  assert.match(report,/<figcaption>Recovery time<\/figcaption>/);
  assert.match(report,/618 \/ 973/);
  const csv=Buffer.from(report.match(/base64,([^"]+)"/)[1],"base64").toString("utf8");
  assert.equal(csv.trimEnd().split("\r\n").length,325);
});

test("generating another baseline for the same date preserves the saved snapshot", () => {
  const directory=fs.mkdtempSync(path.join(os.tmpdir(),"supplychain-baseline-"));
  try {
    const args=[path.join(__dirname,"scripts","freeze-withdrawal-baseline.js"),directory];
    const first=spawnSync(process.execPath,args,{encoding:"utf8"});
    assert.equal(first.status,0,first.stderr);
    const filename=first.stdout.trim();
    const original=fs.readFileSync(filename,"utf8");
    const second=spawnSync(process.execPath,args,{encoding:"utf8"});
    assert.notEqual(second.status,0);
    assert.equal(fs.readFileSync(filename,"utf8"),original);
  }finally{
    for(const name of fs.readdirSync(directory))fs.unlinkSync(path.join(directory,name));
    fs.rmdirSync(directory);
  }
});
