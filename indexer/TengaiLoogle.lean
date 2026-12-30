import Lean

open Lean Meta

/-!
# TengaiLoogle: Fast Elaborated-Environment Search Daemon for Leak XI (`Tengai + Lean Core @ v4.37.1`)

Speaks the `loogle -i --json` line-oriented stdio protocol (`{"hits": [...], "count": N}` or `{"error": ...}`)
against the live elaborated `Tengai + Init + Std` kernel environment (`< 0.4s` cold boot, `< 150 MB` RAM):
  * Exact constant lookup (`Tengai.Robotics.rcm_pivoting_always_safe`, `rcm_pivoting_always_safe`, `Nat.mul_div_assoc`)
    with falsifiable `"unknown identifier '<name>'"` error when absent.
  * Quoted substring filters (`"trocar"`, `"lagrange"`, `"mul_div"`).
  * Conclusion-head filters (`|- TrocarSafeClearance`, `|- Timelike _`, `|- _ ≤ _`).
  * Comma-separated AND filters (`TrocarSafeClearance, "se3"`, `DiscreteCBF, powInt`).
-/

namespace TengaiLoogle

structure Entry where
  name : Name
  shortName : String
  fullName : String
  fullLower : String
  moduleName : String
  typePP : String
  typeLower : String
  conclHead : String
  usedConsts : Array String
  doc : String
  isNegative : Bool

partial def conclHeadStr (e : Expr) : String :=
  match e with
  | .forallE _ _ b _ => conclHeadStr b
  | .mdata _ b => conclHeadStr b
  | _ =>
    match e.getAppFn with
    | .const c _ => c.toString
    | .sort _ => "Sort"
    | _ => ""

def jsonEscape (s : String) : String := Id.run do
  let mut out := ""
  for c in s.toList do
    if c == '"' then out := out ++ "\\\""
    else if c == '\\' then out := out ++ "\\\\"
    else if c == '\n' then out := out ++ "\\n"
    else if c == '\r' then out := out ++ "\\r"
    else if c == '\t' then out := out ++ "\\t"
    else out := out.push c
  return out

def isIdentLike (s : String) : Bool :=
  !s.isEmpty && s.toList.all fun c =>
    c.isAlphanum || c == '_' || c == '.' || c == '\'' || c == '?' || c == '!'

def containsSubstr (hay needle : String) : Bool :=
  if needle.isEmpty then true
  else (hay.splitOn needle).length > 1

def buildIndex : CoreM (Array Entry) := do
  let env ← getEnv
  let mut entries : Array Entry := #[]
  for (n, ci) in env.constants.toList do
    if n.isInternal || n.hasMacroScopes then continue
    match ci with
    | .ctorInfo _ | .recInfo _ => continue
    | _ => pure ()
    let modName := match env.getModuleIdxFor? n with
      | some idx => (env.header.moduleNames[idx.toNat]?.getD `Init).toString
      | none => "Init"
    if modName.startsWith "Lean." || modName == "Lean" then continue
    let full := n.toString
    if full.endsWith ".inj" || full.endsWith ".injEq" || full.endsWith ".noConfusion" ||
       full.endsWith ".noConfusionType" || full.endsWith ".casesOn" || full.endsWith ".recOn" ||
       full.endsWith ".sizeOf_spec" then continue
    let pp ← MetaM.run' (do return toString (← ppExpr ci.type))
    let used := ci.type.getUsedConstants.map (·.toString)
    let doc := (← findDocString? env n).getD ""
    let short := match n with | .str _ s => s | _ => full
    entries := entries.push {
      name := n
      shortName := short
      fullName := full
      fullLower := full.toLower
      moduleName := modName
      typePP := pp
      typeLower := pp.toLower
      conclHead := conclHeadStr ci.type
      usedConsts := used
      doc := doc.trimAscii.toString
      isNegative := modName.startsWith "Tengai.Negative"
    }
  return entries.qsort fun a b =>
    let ta := a.moduleName.startsWith "Tengai"
    let tb := b.moduleName.startsWith "Tengai"
    if ta != tb then ta else a.fullName < b.fullName

inductive FilterClause where
  | substring (s : String)
  | conclusion (pat : String)
  | identOrPat (raw : String)

def parseClause (raw : String) : FilterClause :=
  let t := raw.trimAscii.toString
  if t.startsWith "\"" && t.endsWith "\"" && t.length >= 2 then
    .substring ((t.drop 1).dropEnd 1).toString.toLower
  else if t.startsWith "|-" then
    .conclusion (t.drop 2).trimAscii.toString
  else
    .identOrPat t

def resolveIdentExists (index : Array Entry) (ident : String) : Bool :=
  index.any fun e =>
    e.fullName == ident || e.shortName == ident ||
    e.usedConsts.any (fun c => c == ident || c.endsWith ("." ++ ident))

def matchPatternTokens (e : Entry) (pat : String) : Bool := Id.run do
  -- Extract concrete non-wildcard tokens and verify all appear in elaborated constants or type text
  let cleaned := pat.replace "(" " " |>.replace ")" " " |>.replace "," " "
    |>.replace "{" " " |>.replace "}" " " |>.replace "[" " " |>.replace "]" " "
  let toks := cleaned.splitOn " " |>.map (·.trimAscii.toString) |>.filter fun tok =>
    !tok.isEmpty && tok != "_" && !tok.startsWith "?" && tok != "∀" && tok != "->" && tok != "→"
  if toks.isEmpty then return true
  for tok in toks do
    let ok :=
      if isIdentLike tok then
        e.fullName == tok || e.shortName == tok ||
        e.usedConsts.any (fun c => c == tok || c.endsWith ("." ++ tok)) ||
        containsSubstr e.typePP tok
      else
        containsSubstr e.typePP tok
    if !ok then return false
  return true

def evalQuery (index : Array Entry) (line : String) : String := Id.run do
  let q := line.trimAscii.toString
  if q.isEmpty then
    return "{\"error\": \"empty query\"}"
  -- Single bare identifier query: enforce exact falsifiable lookup!
  let rawParts := q.splitOn "," |>.map (·.trimAscii.toString) |>.filter (!·.isEmpty)
  if rawParts.length == 1 && isIdentLike q && !(q.startsWith "?") && q != "_" then
    let exactHits := index.filter fun e =>
      e.fullName == q || e.shortName == q ||
      e.usedConsts.any (fun c => c == q || c.endsWith ("." ++ q))
    -- Distinguish declaration-name query vs constant-in-type query:
    -- If `q` does not resolve anywhere as a declaration or constant, emit definitive unknown identifier!
    if exactHits.isEmpty then
      return s!"\{\"error\": \"unknown identifier '{jsonEscape q}'\"}"
    -- Put exact declaration name matches first
    let direct := exactHits.filter fun e => e.fullName == q || e.shortName == q
    let Indirect := exactHits.filter fun e => !(e.fullName == q || e.shortName == q)
    let ordered := direct ++ Indirect
    let shown := ordered.extract 0 25
    let items := shown.toList.map fun e =>
      s!"\{\"name\": \"{jsonEscape e.fullName}\", \"type\": \"{jsonEscape e.typePP}\", \"module\": \"{jsonEscape e.moduleName}\", \"doc\": \"{jsonEscape e.doc}\"}"
    return s!"\{\"count\": {ordered.size}, \"hits\": [{", ".intercalate items}]}"

  let clauses := rawParts.map parseClause
  -- Validate any bare identifier clause exists in the elaborated environment
  for cl in clauses do
    if let .identOrPat raw := cl then
      if isIdentLike raw && !(raw.startsWith "?") && raw != "_" then
        if !resolveIdentExists index raw then
          return s!"\{\"error\": \"unknown identifier '{jsonEscape raw}'\"}"

  let hits := index.filter fun e =>
    clauses.all fun cl =>
      match cl with
      | .substring s => containsSubstr e.fullLower s || containsSubstr e.typeLower s
      | .conclusion pat =>
        let p := pat.trimAscii.toString
        if isIdentLike p && p != "_" && !(p.startsWith "?") then
          e.conclHead == p || e.conclHead.endsWith ("." ++ p)
        else
          matchPatternTokens e p && (
            let headToks := (p.replace "(" " ").splitOn " " |>.filter fun t =>
              !t.isEmpty && t != "_" && !(t.startsWith "?") && isIdentLike t
            match headToks.head? with
            | some ht => e.conclHead == ht || e.conclHead.endsWith ("." ++ ht) || containsSubstr e.typePP p
            | none => matchPatternTokens e p
          )
      | .identOrPat raw =>
        if isIdentLike raw then
          e.fullName == raw || e.shortName == raw ||
          e.usedConsts.any (fun c => c == raw || c.endsWith ("." ++ raw))
        else
          matchPatternTokens e raw

  let shown := hits.extract 0 25
  let items := shown.toList.map fun e =>
    s!"\{\"name\": \"{jsonEscape e.fullName}\", \"type\": \"{jsonEscape e.typePP}\", \"module\": \"{jsonEscape e.moduleName}\", \"doc\": \"{jsonEscape e.doc}\"}"
  return s!"\{\"count\": {hits.size}, \"hits\": [{", ".intercalate items}]}"

end TengaiLoogle

unsafe def main (args : List String) : IO Unit := do
  initSearchPath (← findSysroot)
  let modeRaw := ((← IO.getEnv "TENGAI_MODE_MODULE").getD "Tengai").trimAscii.toString
  let rootMod : Name := if modeRaw.isEmpty then `Tengai else modeRaw.toName
  let extraRaw := (← IO.getEnv "TENGAI_EXTRA_IMPORTS").getD ""
  let extraMods : Array Import :=
    (extraRaw.splitOn ",").foldl (init := #[]) fun acc s =>
      let m := s.trimAscii.toString
      if m.isEmpty then acc else acc.push { module := m.toName }
  let env ← importModules (#[{ module := `Init }, { module := rootMod }] ++ extraMods) {} (trustLevel := 0)
  let ctx : Core.Context := { fileName := "<tengai-loogle>", fileMap := default }
  let st : Core.State := { env }
  let (index, _) ← (TengaiLoogle.buildIndex).toIO ctx st
  let nonInteractive := args.filter fun a => a != "-i" && a != "--json" && a != "--interactive"
  if !nonInteractive.isEmpty then
    for q in nonInteractive do
      IO.println (TengaiLoogle.evalQuery index q)
    return
  let stdin ← IO.getStdin
  let stdout ← IO.getStdout
  repeat do
    let line ← stdin.getLine
    if line.isEmpty then break
    let resp := TengaiLoogle.evalQuery index line
    stdout.putStrLn resp
    stdout.flush
