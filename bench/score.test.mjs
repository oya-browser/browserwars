// Prove that recording observations preserves a registration and changing the study breaks it.
import {expect, test} from "bun:test";
import {spawnSync} from "node:child_process";

function invoke(script,args,input = "") {
  return spawnSync(process.execPath,["--no-env-file","bench/"+script+".mjs", ...args],{input, encoding:"utf8",env:{}});
}

test("a registered plan accepts matching results and rejects a changed budget",()=>{
  const sheet=JSON.parse(invoke("plan",["Carelon","Steel","Enterprise","Verified completion","Chromium","123"]).stdout);
  sheet.date="2026-12-12";
  sheet.versions={oya:"1",peer:"2"};
  Object.assign(sheet.settings,{taskId:"synthetic",region:"us",startingState:"fresh",fixedVersion:"1"});
  for(const key in sheet.settings) if(key.endsWith("Hash")) sheet.settings[key]="a".repeat(64);
  const registration=JSON.parse(invoke("score",[],JSON.stringify(sheet)).stdout);
  expect(registration.result).toBeNull();
  let id=0;
  for(const pair of sheet.pairs) for(const side of ["peer","oya"]) {
    Object.assign(pair[side],{observed:sheet.settings,version:sheet.versions[side],trace:String(++id).padStart(64,"0"),
      wallMs:123,outcome:"pass",input:10,output:10,calls:1});
  }
  const score=()=>invoke("score",[registration.lock],JSON.stringify(sheet));
  expect(JSON.parse(score().stdout).result.leader).toBe("tie");
  sheet.settings.timeoutMs++;
  expect(score().stderr).toContain("registered SHA-256");
});
