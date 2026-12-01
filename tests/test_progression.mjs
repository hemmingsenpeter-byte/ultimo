import assert from "node:assert/strict";
import test from "node:test";
import {fresh} from "../platform/state.mjs";
import {appendAttempt,evidenceTargets,makePortfolio,newAttempt} from "../platform/portfolio.mjs";
import {progressionSummary} from "../platform/progression.mjs";

const date="2026-11-29";
const rubric={version:"sha256:"+"a".repeat(64),criterion:"Apply the idea to a fictional case and explain its limits.",levels:Array.from({length:7},(_,level)=>"Draft criterion at level "+level)};
const lesson=(course,id,authored=true)=>({id,title:"Lesson "+id,competency:course+"."+id,evidence_criterion:rubric.criterion,...(authored?{evidence_rubric:structuredClone(rubric)}:{})});
const data={courses:[
 {id:"INT-101",title:"Authored learning course",faculty:"INT",authored:true,prerequisites:[],lessons:[lesson("INT-101","L01"),lesson("INT-101","L02")]},
 {id:"MEN-101",title:"Authored habit course",faculty:"MEN",authored:true,prerequisites:["INT-101"],lessons:[lesson("MEN-101","L01")]},
 {id:"INT-102",title:"Planned course",faculty:"INT",authored:false,prerequisites:[],lessons:[lesson("INT-102","L01",false)]}
]};
let sequence=0;
function portfolio(key,overrides={},curriculum=data){
 const target=evidenceTargets(curriculum).get(key),suffix=++sequence;
 const attempt=newAttempt(target,{id:"attempt-"+suffix,date:"2026-11-28",note:"PRIVATE FICTIONAL NOTE "+suffix,judgement:"meets",reassessOn:null,...overrides});
 return makePortfolio(target,{id:"record-"+suffix,attempt});
}
const summary=(records=[],extra={},curriculum=data,asOf=date)=>progressionSummary({...fresh(),...extra,portfolios:records},curriculum,asOf);
const criterion=(result,key)=>result.courses.flatMap(course=>course.criteria).find(item=>item.key===key);

test("missing authored evidence and unavailable planned criteria have separate counts",()=>{
 const result=summary();
 assert.deepEqual(result.totals,{courses:3,authoredCourses:2,plannedCourses:1,criteria:4,authoredCriteria:3,plannedCriteria:1,withEvidence:0,missingEvidence:3,readyCriteria:0,records:0,attempts:0,historicalAttempts:0,staleRecords:0,dueRecords:0,futureRecords:0,readyCourses:0});
 assert.deepEqual(criterion(result,"INT-101.L01").blockers,["missing_evidence"]);
 assert.deepEqual(criterion(result,"INT-102.L01").blockers,["planned"]);
 assert.equal(criterion(result,"INT-102.L01").currentRubricVersion,null);
 assert.equal(result.courses[2].readyToPrepareReview,false);
});

test("reading, quizzes and legacy course notes do not become criterion evidence",()=>{
 const state={version:1,completed:{"INT-101.L01":"2026-11-28","INT-101.L02":"2026-11-28"},quizzes:{"INT-101.L01":{correct:3,total:3,date:"2026-11-28"}},evidence:[{id:"legacy",course:"INT-101",date:"2026-11-28",note:"Fictional course note"}]};
 const result=progressionSummary(state,data,date);
 assert.deepEqual(result.courses[0].reading,{markedRead:2,total:2});
 assert.equal(result.totals.withEvidence,0);
 assert.equal(result.courses[0].readyToPrepareReview,false);
 assert.equal(state.version,1);
 assert.equal(Object.hasOwn(state,"portfolios"),false);
});

test("all authored criteria need current self-assessed records to prepare a review",()=>{
 const first=portfolio("INT-101.L01"),second=portfolio("INT-101.L02");
 assert.equal(summary([first]).courses[0].readyToPrepareReview,false);
 const result=summary([first,second]);
 assert.equal(result.courses[0].readyToPrepareReview,true);
 assert.deepEqual(result.courses[0].blockers,[]);
 assert.equal(result.totals.readyCourses,1);
 assert.equal(result.totals.readyCriteria,2);
 assert.equal(result.courses[0].reading.markedRead,0);
 assert.equal(result.courses[2].readyToPrepareReview,false);
});

test("multiple records cannot inflate criterion coverage or hide mixed latest judgements",()=>{
 const result=summary([portfolio("INT-101.L01"),portfolio("INT-101.L01",{judgement:"developing"}),portfolio("INT-101.L02")]);
 const row=criterion(result,"INT-101.L01");
 assert.equal(result.totals.withEvidence,2);
 assert.equal(result.totals.records,3);
 assert.deepEqual(row.latestJudgements,{not_yet:0,developing:1,meets:1});
 assert.deepEqual(row.blockers,["developing","mixed_judgements"]);
 assert.equal(row.readyToPrepareReview,false);
 assert.equal(result.courses[0].readyToPrepareReview,false);
});

test("one weaker or stale record still blocks even when a newer separate record meets",()=>{
 const weaker=portfolio("INT-101.L01",{judgement:"not_yet",date:"2026-11-20"});
 const meets=portfolio("INT-101.L01");
 assert.ok(criterion(summary([weaker,meets]),"INT-101.L01").blockers.includes("not_yet"));
 const stale=structuredClone(meets);stale.id="stale-record";stale.attempts[0].id="stale-attempt";stale.attempts[0].rubric.version="sha256:"+"b".repeat(64);
 const row=criterion(summary([stale,meets]),"INT-101.L01");
 assert.deepEqual(row.blockers,["stale_rubric"]);
 assert.equal(row.readyToPrepareReview,false);
});

test("snapshot text and every level must match even if an imported hash matches",()=>{
 for(const mutate of [saved=>{saved.criterion="A different saved criterion";},saved=>{saved.levels[4]="Different saved level";},saved=>{saved.version="sha256:"+"b".repeat(64); }]){
  const record=portfolio("INT-101.L01");mutate(record.attempts[0].rubric);
  const result=summary([record]);
  assert.equal(criterion(result,"INT-101.L01").records[0].stale,true);
  assert.equal(result.totals.staleRecords,1);
  assert.equal(result.totals.readyCriteria,0);
 }
});

test("only the latest attempt of each record controls freshness and judgement",()=>{
 const old=portfolio("INT-101.L01",{judgement:"not_yet",date:"2026-11-20",reassessOn:"2026-11-21"});
 old.attempts[0].rubric.version="sha256:"+"b".repeat(64);
 const target=evidenceTargets(data).get("INT-101.L01");
 const record=appendAttempt(old,target,newAttempt(target,{id:"current-reassessment",date:"2026-11-28",note:"Another fictional practice attempt",judgement:"meets",reassessOn:null}));
 const result=summary([record]),row=criterion(result,"INT-101.L01");
 assert.equal(row.readyToPrepareReview,true);
 assert.equal(row.attemptCount,2);
 assert.equal(row.historicalAttemptCount,1);
 assert.equal(row.records[0].latestDate,"2026-11-28");
 assert.equal(result.totals.staleRecords,0);
 assert.equal(result.totals.dueRecords,0);
 assert.equal(result.totals.historicalAttempts,1);
});

test("due today and overdue follow-ups block; tomorrow and no reminder do not",()=>{
 for(const [reassessOn,due] of [["2026-11-28",true],[date,true],["2026-11-30",false],[null,false]]){
  const result=summary([portfolio("INT-101.L01",{reassessOn})]);
  const row=criterion(result,"INT-101.L01");
  assert.equal(row.records[0].due,due);
  assert.equal(row.blockers.includes("reassessment_due"),due);
  assert.equal(row.readyToPrepareReview,!due);
 }
});

test("future-dated latest attempts block without erasing or changing history",()=>{
 const record=portfolio("INT-101.L01",{date:"2026-12-01"});
 const before=JSON.stringify(record),row=criterion(summary([record]),"INT-101.L01");
 assert.equal(row.records[0].futureDated,true);
 assert.deepEqual(row.blockers,["future_attempt"]);
 assert.equal(row.readyToPrepareReview,false);
 assert.equal(JSON.stringify(record),before);
 assert.equal(criterion(summary([record],{},data,"2026-12-01"),"INT-101.L01").readyToPrepareReview,true);
});

test("same-date reassessments use explicit append order",()=>{
 const previous=portfolio("INT-101.L01",{judgement:"developing"}),target=evidenceTargets(data).get("INT-101.L01");
 const record=appendAttempt(previous,target,newAttempt(target,{id:"same-day-last",date:"2026-11-28",note:"Fictional correction on the same date",judgement:"meets",reassessOn:null}));
 const row=criterion(summary([record]),"INT-101.L01");
 assert.equal(row.latestJudgements.meets,1);
 assert.equal(row.latestJudgements.developing,0);
 assert.equal(row.readyToPrepareReview,true);
});

test("criterion readiness does not depend on reading its prerequisite course",()=>{
 const result=summary([portfolio("MEN-101.L01")]);
 assert.equal(result.courses[1].readyToPrepareReview,true);
 assert.equal(result.courses[0].reading.markedRead,0);
 assert.equal(result.courses[1].reading.markedRead,0);
});

test("empty courses and an empty catalogue cannot create readiness",()=>{
 const curriculum={courses:[{id:"INT-101",title:"Empty draft",faculty:"INT",authored:true,lessons:[]}]};
 const result=summary([],{},curriculum);
 assert.equal(result.courses[0].readyToPrepareReview,false);
 assert.deepEqual(result.courses[0].blockers,["missing_criteria"]);
 assert.equal(result.totals.readyCourses,0);
 assert.deepEqual(summary([],{}, {courses:[]}).courses,[]);
});

test("unknown, planned and mismatched evidence targets fail closed",()=>{
 const record=portfolio("INT-101.L01");
 for(const changed of [{...record,course:"UNK-101"},{...record,course:"INT-102"},{...record,lesson:"L99"},{...record,competency:"INT.learning"}])assert.throws(()=>summary([changed]),/unknown lesson or competency/);
 assert.throws(()=>summary([record,record]),/Duplicate/);
 assert.throws(()=>summary([{...record,attempts:[]}]),/history/);
});

test("invalid dates, modern state without portfolios and malformed curriculum fail closed",()=>{
 for(const invalid of ["2026-02-29","2026-11-31","2026-1-01",null,undefined])assert.throws(()=>progressionSummary(fresh(),data,invalid),/valid YYYY-MM-DD/);
 assert.throws(()=>progressionSummary({version:2},data,date),/portfolios collection/);
 assert.throws(()=>progressionSummary({version:3,portfolios:[]},data,date),/Unsupported/);
 assert.throws(()=>summary([],{}, {courses:[data.courses[0],data.courses[0]]}),/Duplicate progression course/);
 assert.throws(()=>summary([],{}, {courses:[{...data.courses[0],lessons:[{...data.courses[0].lessons[0],competency:"other"}]}]}),/competency does not match/);
});

test("reports contain metadata only and cannot award levels or import forged authority",()=>{
 const record=portfolio("INT-101.L01"),forged={...record,verified:true,reviewer:"Pretend reviewer",level:6};
 forged.attempts=[{...record.attempts[0],verified:true,reviewer:"Pretend reviewer",level:6}];
 const result=summary([forged]),serialized=JSON.stringify(result);
 for(const privateOrAuthority of [record.attempts[0].note,"Pretend reviewer",'"note"','"verified"','"reviewer"','"level"'])assert.equal(serialized.includes(privateOrAuthority),false);
 assert.equal(criterion(result,"INT-101.L01").readyToPrepareReview,true);
 assert.equal(Object.hasOwn(criterion(result,"INT-101.L01"),"competent"),false);
});

test("the derivation is deterministic and does not mutate or alias frozen inputs",()=>{
 const state={...fresh(),portfolios:[portfolio("INT-101.L01")]};
 const freeze=value=>{if(value&&typeof value==="object"){Object.values(value).forEach(freeze);Object.freeze(value);}return value;};
 const curriculum=structuredClone(data),beforeState=JSON.stringify(state),beforeData=JSON.stringify(curriculum);
 freeze(state);freeze(curriculum);
 const first=progressionSummary(state,curriculum,date),second=progressionSummary(state,curriculum,date);
 assert.deepEqual(first,second);
 first.courses[0].criteria[0].records[0].judgement="not_yet";
 first.courses[0].criteria[0].blockers.push("caller-edit");
 assert.deepEqual(progressionSummary(state,curriculum,date),second);
 assert.equal(JSON.stringify(state),beforeState);
 assert.equal(JSON.stringify(curriculum),beforeData);
});
