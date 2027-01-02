# What the judge lets pass

A clean run says only that nothing happened but what stands here. Of each: what it allows, why, and where a user reads it. **Not told** means that he doesn't.

Two judges look at every run. The **large one** knows what each machine may send and show, and has all the excuses of sections 2 to 6. The **small one** (`door.blood`) knows only paths and bytes: what a program wrote is in the folder or the history, or `lost` has grown, and at the moment of `fsync` and `sync` it is somewhere. It has only those of section 7. So an excuse of the large one can no longer hide that contents are gone, except in runs with a small history.

"Of 38,000" or "of 18,000": so many runs (150 and 300 steps, in five and four kinds) fail if this excuse alone is switched off.

## 1. Taken out or narrowed for 0.1.1

| It allowed | Now | What came up |
| --- | --- | --- |
| A machine that was taken for a copy after a restore needn't count what is gone | It counts at least one loss, and `sync` fails once | **The silent loss when a restore is undone** (720000006): 74 of 12,000 runs of that kind |
| After a change by hand, nobody asked for contents any more, until the end of the run | Asked for, unless the history was cut | Nothing in 40,000 |
| The same for a machine that was once taken for a copy | Asked for | Nothing in 64,000 |
| After a power cut nothing that was written before was asked for, also if it was on the disk. The guide promises all but the last second | Every write with a record that is left is asked for | Nothing in 140,000 |
| A file that the server has forgotten was excused once `lost` was above 0, even if it had counted something else | Only if `lost` has grown since the write | Nothing in 108,000 |
| Who once removed a file writes into nothing for ever, even if the file has a name again | Only as long as it has none | Nothing in 108,000 |
| A push could remove a name that no program had touched | Only after a restore, and only for a file that a program there moved or removed | Nothing new in 108,000 |
| A read of what a restore took could give any bytes | Only those of a version that the machine may have | Nothing in 108,000 |
| What a restore cost a machine was worked out from the numbers of its pushes, as the client does | The judge also asks whether the last push that the machine knows of is still in what the server has | **A second way to the silent loss when a restore is undone** (720401010), found by the small judge: 3 of 20,000 runs of that kind |
| An `fsync` could fail without a reason | It needs one | A false alarm (74007361): `lost` counts 1 and `fsync` fails for a file that a program here removed. Its contents are in the history |

## 2. Contents that may be gone

| What it allows | Why | Who tells the user |
| --- | --- | --- |
| Everything that the cloud got since the backup | A restore is that | README, USE (`lost`), both guides |
| The last second before a power cut | There is no `fsync` after each write | README: "a power cut after about a second" |
| Everything unsent after `discard`, or of a machine that never comes back | That is what was asked for | USE (`discard`), README ("the loss of the whole machine after a few seconds online") |
| Of several saves that go out together only the last is in the history | One push has one version of each file | README, USE |
| What a program here wrote into a file that a program here had removed or replaced | As in any folder | nobody has to |
| What lost is in no history that has been cut, or is too small for it | A12 | README: "less only if it would fill the server" |
| A write into an open file that others removed longer ago than the history goes back. `lost` counts it, `fsync` fails | The server doesn't know the file any more | USE (`lost`, "Rarely it is something else") |
| What a large file needs and nobody has any more. The judge works out by itself which files that are, and what has to wait with them. All else must be sent, also what is written into an open file whose name such a change took: after a `discard` it has the name again | A6, after a restore | README ("Also after that"), USE (`contents are gone`) |
| After a `discard` of such contents, an error from an open file that something thrown away had replaced or named: if it is asked within 30 seconds, and for good if the server doesn't have the file or has it under another number | The client asks the server first. The judge doesn't see whether the error had to be: in one case it needn't (CHECKS, "an open file can be an error for good") | USE (`discard`) |
| After such a `discard`, a change that the judge took for thrown away still arrives | What waits for the contents isn't always clear from outside. It does check that no more goes than the status had announced (A7) | USE (`gone_changes`) |
| A machine that comes back as a new client, since it was taken for a copy, may count one loss for all that is gone | It can't know how many of its pushes had arrived | USE (`lost`) |
| Contents that a machine has to send and doesn't have, if the bucket has them | It can load them. If it doesn't, the change never arrives, and that fails (B11) | nobody has to. 10 of 18,000 |
| While `refused` says something, nothing unsent is asked for | The status has said it | USE (`refused`) |

## 3. `fsync` and `sync` may say Ok

| Though | Why | Who tells the user |
| --- | --- | --- |
| the contents lost to another save, and are only in the history | They are saved (DESIGN 7) | README: "the save that arrives last wins" |
| another machine took the name, and the contents are only in the history | The same. 9 of 18,000. Three were read: they are there, or `lost` counts them. For all of them the judge asks just that | README: "Two machines make the same new file", "a file that was just saved is missing" |
| a `chmod` had no effect, because others removed the file or its folder meanwhile | A mode alone brings nothing back (DESIGN 5) | USE (676090293 in CHECKS) |
| a program here has removed or replaced the file or the folder that is synced | Nothing is left that could be saved | nobody has to. 1 of 18,000 |
| `sync` failed once for a loss, and the next one doesn't | Said once | USE |
| a name isn't where it was put, since others changed something there at the same moment | Section 4 | README: "Very rarely" |
| times that a program sets | **Never asked for, and no program in the world sets one** | **Not told,** and not checked |

## 4. Who wins

The contents of whoever loses are in the history in all of these, and the judge asks for that.

| What it allows | Why | Runs |
| --- | --- | --- |
| What started more than 10 seconds ago loses (C3) | README, "unless that machine was more than 10 seconds behind" | |
| Of two writes at the same moment either may win. Also if the history has dropped what one started from, or if its own earlier save had lost | Nobody could say which is right | 0 of 38,000 |
| A name isn't judged if others changed it, its folder, or the file, or the other end of a move, since the program knew it (12 conditions: `free`, `taken`, `through`, `homeless`, ...) | Who changed what last can't be said for a move with two ends | each 0 to 4 of 38,000, 9 in all |
| Nor after an own push that lost to others | What builds on that is hard to say | 2 of 38,000 |
| A folder with something in it stays, whatever was to replace or remove it (C7) | Better too much than too little | with the line above |
| A removal doesn't count if others wrote to the file meanwhile (C4) | README: "a deleted file comes back", USE | |
| Two folders made at one name are one. Two files: one of them is in the history | C5 | |
| The seven known kinds (`kinds.blood`) | DESIGN 12 | README: two times "Very rarely" |

## 5. After a restore

README says: "Rarely, and even if `lost` is 0, that goes wrong: a file is empty, has older contents or is missing". USE adds "or something is back in its old place". All of these are meant by that.

| What it allows | Why | Runs |
| --- | --- | --- |
| Names aren't judged by who won, but by what the machine showed when it heard of the restore: paths, contents and modes | There is no common past | 0 of 18,000 |
| That isn't asked if RosFS was started anew before it heard of the restore, or if it was taken for a copy | It doesn't know what it showed. Contents are still asked for, and what it gives up must be counted | 0 of 18,000 |
| Nor where others had changed the path between what the machine knew and the backup, nor for the two ends of an exchange, nor under a folder whose move was undone | Theirs may be newer | 2 of 18,000, all others 0 |
| Nor if a program went on there before everything had arrived | What is right then can't be said from outside | |
| What is made again may come under any name that the file had, and in several steps | It has a new number | 0 of 18,000 |
| What a machine that was taken for a copy sends under new numbers is taken as it comes. That all of it arrives is asked for | It can't know which of its pushes had arrived | 2 of 18,000 |
| An earlier name needn't come if a later one is there | It would only be taken away again | |
| Mode 0600 (0700 for a folder) if the process no longer knew the mode. Also after 30 days without a name | It isn't written down | USE, for the 30 days. The first is counted in `lost` |
| `wait` says "visible" for a revision that the restore took | Numbers only grow | USE (`wait`) |

## 6. What is shown, and errors

| What it allows | Why | Who tells the user |
| --- | --- | --- |
| Old contents or names until the news is there, or while the server has yet to say what the last push did | README: "within a second or two, not at once" | README. 3 of 18,000 |
| Where two answers can be right, either (three at most), and the one given must fit what comes in the end | The server decides | B6 and B11 ask in the end |
| What is about something that was gone for more than 10 seconds: what the client says it will be. It is held to that | It knows more than the judge | 0 of 18,000 |
| A file open without a name: what it had before or after others changed it, if that came with its removal. All looks at it see the same one | Both were true once | nobody has to |
| A listing isn't judged if a notice for Linux was still on its way when it began, or if it fails | Linux may take it from its own | 0 of 18,000 |
| EIO or ESTALE: after 30 seconds without a connection, after 60 seconds without an answer, while something is `refused` | F2, F5 | README, USE |
| EIO or ESTALE from a file that is open and has no name: after a crash of RosFS | DESIGN 12 | README: "files that were open and already deleted are gone" |
| The same after a restore, for ever | Its file is gone | USE: "start programs anew that keep files open". 269 of 18,000 |
| The same after `discard` | The file was never sent | USE (`discard`). 60 of 18,000, those read were new files that had just been given up |
| ESTALE from a path through a folder that is gone | Linux looks again | DESIGN 9 |
| What `rosfs restore` answers on a machine isn't looked at, only what the host program hears | The judge doesn't see it | checked by other tests (`app`, `server`) |
| `wait` for a revision that doesn't exist yet may wait for ever | That is what it is for | USE |

## 7. The small judge

| What it allows | Why |
| --- | --- |
| Nothing is asked in runs with a small history (4 in 10) | What lost may be gone there, and it can't tell |
| Once `lost` has grown, nothing that the machine wrote into files opened before is asked for in the end | Nobody can say what was counted |
| What may have been overwritten, cut or removed by any program, under any name that it may have, isn't asked for | It knows only paths. So it misses contents that are gone at the very moment when somebody else opens the same name with `O_TRUNC` |
| After `discard`, a power cut, and bringing something back by hand, nothing from before is asked for | It can't tell what belongs to it. The large one does for the power cut |
| Nothing while `refused` says something | It has been said |

## 8. What nobody asks, or what never happens in the world

- Times, owners and link counts: no program sets a time or an owner, and nobody compares link counts.
- Writes through memory (`mmap`), `app/mount`, `pkg/fuse`, a full disk of the server.
- Both cores are from one commit: 0.1.0 with 0.1.1, and a journal that 0.1.0 left, aren't tried here.
- The old server that goes on beside the new one. Only its deletes arrive after the step back (A11). A backup of machines and server together.
- What a machine shows whose state folder was copied or put back to an older day. From then on only the server is judged.
- Which of the packs in the bucket are never needed again (only that none is missing).
