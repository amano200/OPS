#!/usr/bin/env python3
"""Static validation of historical PGN and the OPS shipping assets."""
import base64
import gzip
import json
import pathlib
import re
from ops_pipeline import ROOT, PGN, read_games, identity


def main():
    games = read_games(PGN.read_text(encoding='utf-8-sig'))
    if len(games) < 46:
        raise AssertionError(f'Nur {len(games)} Vereinspartien (erwartet mindestens 46).')
    if len(set(identity(g) for g in games)) != len(games):
        raise AssertionError('Doppelte Partien in verein.pgn vorhanden.')
    html = (ROOT / 'index.html').read_text(encoding='utf-8')
    blocks = re.findall(r"await gun\('([A-Za-z0-9+/=]+)'\)", html)
    if len(blocks) != 3:
        raise AssertionError('OPS enthaelt nicht die erwarteten drei eingebetteten Bloecke.')
    pgn = gzip.decompress(base64.b64decode(blocks[1])).decode('utf-8')
    if pgn.strip() != PGN.read_text(encoding='utf-8').strip():
        raise AssertionError('Eingebettete Partien sind nicht mit verein.pgn synchronisiert.')
    js = gzip.decompress(base64.b64decode(blocks[2])).decode('utf-8')
    if 'await importPreparedClubTasks();' not in js:
        raise AssertionError('Automatischer Aufgabenimport ist nicht aktiv.')

    # OPS 3b.22: validate the shipped application, not only the Python pipeline.
    if "version:'3b.23'" not in js or 'OPS 3b.23 wird geladen' not in html:
        raise AssertionError('OPS 3b.23 Version wurde nicht korrekt synchronisiert.')
    for marker in [
        "shortHumanEval(cached.ev,currentPuzzle?.side||'w')",
        "showPvContinuation(fen,r30,r30.depth||30)",
        "showPvContinuation(fen,cached,cached.depth)",
        "openPv('user');renderPvAt(1)",
        "pv:userPvData.moves.slice(1)",
        "await importPreparedClubTasks();",
    ]:
        if marker not in js: raise AssertionError('OPS-Funktion fehlt: ' + marker)
    import subprocess
    syntax = subprocess.run(['node','--check'],input=js,text=True,capture_output=True)
    if syntax.returncode: raise AssertionError('JS-Syntax: ' + syntax.stderr[-1000:])
    snippet = js[js.index('function shortHumanEval('):js.index('function updatePvButtons(')]
    t = snippet + """
const assert=require('node:assert/strict');
assert.equal(shortHumanEval({type:'cp',cp:170},'b'),'−1.7');
assert.equal(shortHumanEval({type:'cp',cp:-170},'w'),'−1.7');
assert.equal(shortHumanEval({type:'cp',cp:-170},'b'),'+1.7');
assert.equal(shortHumanEval({type:'mate',mate:3},'b'),'−M3');
"""
    check = subprocess.run(['node','-'],input=t,text=True,capture_output=True)
    if check.returncode: raise AssertionError('Vorzeichen: ' + check.stderr[-1000:])

    # Regression: M5 versus +13.6 with equal WDL must not be a failed task.
    grading = '\n'.join([
        js[js.index('function dayMs('):js.index('function isDue(')],
        js[js.index('function evalFromResult('):js.index('function humanEval(')],
        js[js.index('function wdlForSide('):js.index('function practicalPriorityMultiplier(')],
    ]) + r"""
const assert=require('node:assert/strict');
const mate={type:'mate',mate:5};
const cp=n=>({type:'cp',cp:n});
const win=wdlForSide({wdl:[1000,0,0]});
const flippedWin=wdlForSide({wdl:[0,0,1000]},true);
const wdl=(w,d,l)=>wdlForSide({wdl:[w,d,l]});
assert.equal(gradeAnswer(mate,cp(1360),win,flippedWin).outcome,'acceptable');
assert.equal(gradeAnswer(mate,cp(600),win,wdl(950,50,0)).outcome,'acceptable');
assert.equal(gradeAnswer(mate,cp(500),win,wdl(920,80,0)).outcome,'partial');
assert.equal(gradeAnswer(mate,cp(510),win,wdl(800,200,0)).outcome,'wrong');
assert.equal(gradeAnswer(mate,cp(0),win,wdl(0,1000,0)).outcome,'wrong');
assert.equal(gradeAnswer(mate,{type:'mate',mate:-3},win,wdl(0,0,1000)).outcome,'wrong');
assert.equal(gradeAnswer(mate,{type:'mate',mate:9},win,win).outcome,'correct');
assert.equal(gradeAnswer(mate,cp(1360),null,null).outcome,'acceptable');
assert.equal(gradeAnswer(mate,cp(200),null,null).outcome,'wrong');
assert.equal(gradeAnswer(cp(700),cp(550),win,win).outcome,'acceptable');
assert.equal(gradeAnswer(cp(150),cp(130),null,null).outcome,'correct');
assert.equal(gradeAnswer(cp(150),cp(-150),wdl(500,500,0),wdl(0,500,500)).outcome,'wrong');
assert.equal(practicalTaskDecision({scoreType:'mate',mate:5,wdl:[1000,0,0]},{scoreType:'cp',scoreCp:-1360,wdl:[0,0,1000]},8590).keep,false);
assert.equal(practicalTaskDecision({scoreType:'mate',mate:5},{scoreType:'cp',scoreCp:-1360},8590).keep,false);
assert.equal(practicalTaskDecision({scoreType:'mate',mate:5,wdl:[1000,0,0]},{scoreType:'cp',scoreCp:0,wdl:[0,1000,0]},9950).keep,true);
assert.equal(storedPracticalDecision({bestScoreType:'mate',bestMate:5,bestWdl:[1000,0,0],actualAfterScoreType:'cp',actualAfterScoreCp:-1360,actualAfterWdl:[0,0,1000]}).keep,false);
assert.equal(storedPracticalDecision({bestScoreType:'mate',bestMate:5,actualAfterScoreType:'cp',actualAfterScoreCp:-1360}).keep,false);
assert.equal(storedPracticalDecision({bestScoreType:'mate',bestMate:5,actualAfterScoreType:'cp',actualAfterScoreCp:0}).keep,true);
const reviews={};function getReviews(){return reviews} function setReviews(r){Object.assign(reviews,r)} function updateCurrentReviewInfo(){}
scheduleReview('test',gradeAnswer(mate,cp(1360),win,flippedWin).outcome);
assert.equal(reviews.test.outcome,'acceptable');assert.equal(reviews.test.intervalDays,21);
assert.equal(reviews.test.failStreak,0);
scheduleReview('bad',gradeAnswer(mate,cp(0),win,wdl(0,1000,0)).outcome);
assert.equal(reviews.bad.intervalDays,3);
console.log('OK: 22 assertions (WDL, mate, perspective, practical filters, review scheduling)');
"""
    check = subprocess.run(['node','-'],input=grading,text=True,capture_output=True)
    if check.returncode: raise AssertionError('OPS WDL-Lernbewertung: ' + check.stderr[-2000:])
    print(check.stdout.strip())

    data = json.loads((ROOT / 'ops-auto-tasks.json').read_text(encoding='utf-8'))
    if data.get('schema') != 'ops-auto-1' or not isinstance(data.get('puzzles'), list):
        raise AssertionError('Ungueltiges OPS-Aufgabenformat.')
    print(f'OK: {len(games)} legal geparste Vereinspartien, importierbare OPS-Daten.')


if __name__ == '__main__':
    main()