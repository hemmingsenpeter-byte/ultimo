import {evidenceTargets,isISODate,validatePortfolios} from "./portfolio.mjs";

// Derived self-assessment diagnostics only: no grades, awards or stored state changes.
const object=value=>value!==null&&typeof value==="object"&&!Array.isArray(value);
const nonempty=value=>typeof value==="string"&&value.trim().length>0;
const unique=items=>[...new Set(items)];
const sameRubric=(saved,current)=>saved.version===current.version
 &&saved.criterion===current.criterion
 &&saved.levels.length===current.levels.length
 &&saved.levels.every((level,index)=>level===current.levels[index]);

function checkCourses(data){
 if(!object(data)||!Array.isArray(data.courses))throw Error("Progression requires curriculum courses.");
 const ids=new Set(),keys=new Set();
 for(const course of data.courses){
  if(!object(course)||typeof course.id!=="string"||!/^[A-Z]{3}-\d{3}$/.test(course.id)
   ||!nonempty(course.title)||typeof course.authored!=="boolean"||!Array.isArray(course.lessons))throw Error("Invalid progression course.");
  if(ids.has(course.id))throw Error("Duplicate progression course ID.");
  ids.add(course.id);
  for(const lesson of course.lessons){
   if(!object(lesson)||typeof lesson.id!=="string"||!/^L\d{2}$/.test(lesson.id)
    ||!nonempty(lesson.title)||!nonempty(lesson.evidence_criterion))throw Error("Invalid progression criterion.");
   const key=course.id+"."+lesson.id;
   if(lesson.competency!==key)throw Error("Progression competency does not match its lesson.");
   if(keys.has(key))throw Error("Duplicate progression criterion ID.");
   keys.add(key);
  }
 }
 return data.courses;
}

function recordSummary(record,rubric,date){
 const latest=record.attempts.at(-1);
 return {id:record.id,latestDate:latest.date,judgement:latest.judgement,reassessOn:latest.reassessOn,
  attemptCount:record.attempts.length,historicalAttemptCount:record.attempts.length-1,
  stale:!sameRubric(latest.rubric,rubric),
  due:latest.reassessOn!==null&&latest.reassessOn<=date,futureDated:latest.date>date};
}

function criterionSummary(course,lesson,records,targets,date){
 const key=course.id+"."+lesson.id,target=targets.get(key);
 const rows=course.authored?records.map(record=>recordSummary(record,target.rubric,date)):[];
 const latestJudgements={not_yet:0,developing:0,meets:0};
 for(const record of rows)latestJudgements[record.judgement]++;
 const blockers=[];
 if(!course.authored)blockers.push("planned");
 else{
  if(!rows.length)blockers.push("missing_evidence");
  if(rows.some(record=>record.stale))blockers.push("stale_rubric");
  if(latestJudgements.not_yet)blockers.push("not_yet");
  if(latestJudgements.developing)blockers.push("developing");
  if(Object.values(latestJudgements).filter(count=>count>0).length>1)blockers.push("mixed_judgements");
  if(rows.some(record=>record.due))blockers.push("reassessment_due");
  if(rows.some(record=>record.futureDated))blockers.push("future_attempt");
 }
 return {key,lesson:lesson.id,competency:lesson.competency,title:lesson.title,authored:course.authored,
  criterion:target?.rubric.criterion??lesson.evidence_criterion,currentRubricVersion:target?.rubric.version??null,
  records:rows,recordCount:rows.length,attemptCount:rows.reduce((sum,record)=>sum+record.attemptCount,0),
  historicalAttemptCount:rows.reduce((sum,record)=>sum+record.historicalAttemptCount,0),
  latestJudgements,readyToPrepareReview:course.authored&&rows.length>0&&blockers.length===0,blockers};
}

/**
 * Summarise current local evidence against public criteria for an explicit date.
 * "Ready" means ready to prepare a human review, never verified competence.
 * Invalid histories fail closed using the same validator as backup restoration.
 */
export function progressionSummary(state,data,date){
 if(!isISODate(date))throw Error("Progression requires a valid YYYY-MM-DD date.");
 if(!object(state)||![1,2].includes(state.version))throw Error("Unsupported learner data version for progression.");
 if(state.version===2&&!Object.hasOwn(state,"portfolios"))throw Error("Version 2 progression requires its portfolios collection.");
 const sourceCourses=checkCourses(data),targets=evidenceTargets(data);
 const records=validatePortfolios(Object.hasOwn(state,"portfolios")?state.portfolios:[],targets);
 const completed=state.completed??{};
 if(!object(completed))throw Error("Invalid reading marks for progression.");
 const byCriterion=new Map();
 for(const record of records){
  const key=record.course+"."+record.lesson;
  if(!byCriterion.has(key))byCriterion.set(key,[]);
  byCriterion.get(key).push(record);
 }
 const courses=sourceCourses.map(course=>{
  const criteria=course.lessons.map(lesson=>criterionSummary(course,lesson,byCriterion.get(course.id+"."+lesson.id)??[],targets,date));
  const blockers=unique(criteria.flatMap(criterion=>criterion.blockers));
  if(!course.authored&&!blockers.includes("planned"))blockers.push("planned");
  if(!criteria.length)blockers.push("missing_criteria");
  return {id:course.id,title:course.title,faculty:course.faculty??null,authored:course.authored,criteria,
   reading:{markedRead:course.authored?course.lessons.filter(lesson=>isISODate(completed[course.id+"."+lesson.id])).length:0,total:course.lessons.length},
   readyToPrepareReview:course.authored&&criteria.length>0&&criteria.every(criterion=>criterion.readyToPrepareReview),blockers};
 });
 const criteria=courses.flatMap(course=>course.criteria),authored=criteria.filter(criterion=>criterion.authored);
 const latest=criteria.flatMap(criterion=>criterion.records);
 const totals={courses:courses.length,authoredCourses:courses.filter(course=>course.authored).length,
  plannedCourses:courses.filter(course=>!course.authored).length,
  criteria:criteria.length,authoredCriteria:authored.length,plannedCriteria:criteria.length-authored.length,
  withEvidence:authored.filter(criterion=>criterion.recordCount>0).length,
  missingEvidence:authored.filter(criterion=>criterion.recordCount===0).length,
  readyCriteria:authored.filter(criterion=>criterion.readyToPrepareReview).length,
  records:records.length,attempts:latest.reduce((sum,record)=>sum+record.attemptCount,0),
  historicalAttempts:latest.reduce((sum,record)=>sum+record.historicalAttemptCount,0),
  staleRecords:latest.filter(record=>record.stale).length,dueRecords:latest.filter(record=>record.due).length,
  futureRecords:latest.filter(record=>record.futureDated).length,
  readyCourses:courses.filter(course=>course.readyToPrepareReview).length};
 return {date,totals,courses};
}
