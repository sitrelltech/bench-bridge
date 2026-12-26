# Bench bridge

A small program for a watch repair shop's bench computer. It runs
[Timegrapher](https://github.com/peterhudson/timegrapher)'s released command line, reads the
JSON it prints, and posts each timing reading to the shop's back office over HTTPS, with the
bench's own token. From its 1.2.0 the program is called Open Timegrapher; its command line is
still `timegrapher`, and this page calls it Timegrapher.

- It only calls out. Nothing connects to it, and it runs no command it was sent.
- It contains no Timegrapher code. Timegrapher is a separate program by another developer;
  the bridge starts it and reads its documented output.
- Python standard library only. Nothing to install with pip.
- A reading is never lost: it is written to an outbox before it is posted and removed only
  when the server says it is stored. The server stores a reading once however often it is sent.

The back office is the shop's own server and is not part of this repository. The bridge
speaks the ten calls listed under "What it sends"; a server that answers them takes its
readings.

## What it does

- **Read from Bench.** It stays running, and when staff ask for a reading in the back office
  it listens for 80 seconds and posts the reading. While it listens it sends the live view,
  so the back office can draw the watch's paper strip a second or two behind the watch.
- **A reading by hand.** `bench-bridge read` takes one reading of a watch you name at the
  bench.
- **The lift angle.** It hands Timegrapher the movement's lift angle the back office holds
  for the watch, so the amplitude is computed with it.
- **Power Reserve Tests.** Started in the back office, a test records until the watch stops,
  up to 80 hours, and the bridge posts how long the watch ran and a table of each hour. With
  Timegrapher 1.1.0 or later a test can be stopped early and keeps the hours so far.
- **The microphone's level.** The bridge sets each stand's microphone for the watch on it as a
  reading begins, so that its sound does not clip: an amplitude read from cut-off ticks is off.
  Where it clips all the same the bridge says so, at the bench and with the figures it sends
  (see "Sound that clips").
- **Nothing done to the watch's sound.** Windows and a computer's maker put sound effects for
  calls on every microphone. The bridge turns them off on the stands' microphones (see "The
  computer's own sound effects").
- **A rate on true time.** Timegrapher corrects a rate for the microphone's clock against the
  computer's. The bridge learns how fast the computer's own clock runs, and corrects for that too
  (see "This computer's own clock").
- **A recording that breaks off starts again**, as when Windows' own sound engine crashes, which
  ends every recording on the computer (see "When a recording breaks off").
- **How the microphones stand.** Staff see in the back office whether each stand's microphone is
  plugged in and how it is set, and whether Windows' sound crashed (see "What the server is told
  of the microphones").

Update the bridge BEFORE Timegrapher: it is written to read the Timegrapher it knows and the
one after it.

## What the bench computer needs

- Windows 10 or 11.
- Open Timegrapher 1.2.0 (Timegrapher 1.1.0 still works, and 1.0.1 without stopping a test
  early), unzipped. Its **Command Line** folder holds `timegrapher.exe`. A bench set up with
  an older Timegrapher moves to a newer one with `bench-bridge timegrapher "<full path to the
  new timegrapher.exe>"`, keeping its token (see "Moving to Open Timegrapher 1.2" below).
- Python 3.11 or newer (3.13 recommended), from python.org.
- This folder, anywhere you keep it, such as `Documents\bench-bridge`.

## Set it up

1. In the back office, an admin adds this bench. The back office shows the bench's **token**
   once and the **address for the bridge**.
2. On the bench computer, in this folder:

   ```
   bench-bridge setup
   ```

   It asks for the address and the token (the token does not show as you paste it), checks
   both with the server, finds Timegrapher and asks which microphone is on the watch stand.
3. Measure the microphone's clock once. It takes 20 minutes, with nothing on the microphone,
   and this computer's own clock must be set from the internet:

   ```
   bench-bridge clock
   ```

   Timegrapher keeps that correction per Windows user, so always run the bridge under the
   sign-in that measured it. Without it, the rate carries the sound card's clock error and the
   reading says the rate was not corrected.
4. Prove the chain with no microphone:

   ```
   bench-bridge selftest
   ```

A lost token cannot be shown again: in the back office, click New token beside the bench
and run setup with the new one. The bench keeps its stations, its settings and any test it
is running. Revoke is for a computer retired for good: adding it again makes a new bench.

## Update it

The bench's settings and its token are kept in this Windows user's own folders (the table
under "What it keeps on this computer"), not beside the program, so an update is only new
program files. Nothing is set up again and no new token is needed.

1. Close the bridge's window. A Power Reserve Test that is recording carries on: its recorder
   is its own program, and the bridge finds it again when it starts. While the bridge is
   closed nothing is reported, though: the shop sees no new figures, a stop asked for is not
   acted on, and the computer is no longer asked to stay awake. With a test running, start
   the bridge again straight away (step 3) and do not wait for the next sign-in.
2. Put the new files **over the old ones, in the same folder**. If the bridge starts at
   sign-in (`autostart on`), the one Startup file holds the full path of the folder it was
   turned on from: unpacked into a new folder, the old bridge still starts at the next
   sign-in and holds the lock, and the new one is refused as a second bridge. If you do want
   a new folder, run `bench-bridge autostart on` again from it, which rewrites that file.
3. Start it: `bench-bridge run`, or the Startup file at the next sign-in. `bench-bridge
   --version` says the version of the files in this folder on its first line, with the
   licence notice under it; the bridge that is running says its own version in the first
   line of its window.

A newer Timegrapher is its own step: `bench-bridge timegrapher "<full path to the new
timegrapher.exe>"`, then start the bridge again.

## Moving to Open Timegrapher 1.2

Update the bridge first, then:

1. Unzip Open Timegrapher 1.2.0 for Windows. It unpacks into a folder of its own, `Open
   Timegrapher 1.2.0`, and its **Command Line** folder holds `timegrapher.exe` as before.
2. Point the bench at it, which checks the program by asking its version and keeps the token:

   ```
   bench-bridge timegrapher "C:\...\Open Timegrapher 1.2.0\Command Line\timegrapher.exe"
   ```

3. Close the bridge's window and start it again. A Power Reserve Test already recording
   carries on with the Timegrapher it started with; the next one uses 1.2.

What 1.2 changes at the bench:

- **No figures where no watch was heard.** Noise, hiss or an empty stand no longer gives a
  beat rate, beats or an amplitude. A check of an empty stand reads "no regular beat heard"
  and now goes with no beat rate at all (1.1 named a rate it guessed from the noise).
- **Figures can go blank for a moment.** 1.2 gives no figures on only a second or two of
  beats, as after a knock or a dropout, and none while no watch is heard. The running figures
  of a check, and the latest reading of a Power Reserve Test, then show none, and the test's
  trend has a gap there. Nothing is filled in, and the check or the test goes on.
- **A watch read at a rate it does not beat at gives no rate.** A Power Reserve Test holds
  the beat rate its first 45 seconds found. If that read found the wrong rate (a knock or a
  loud voice during it), 1.2 reads no rate at the rate held, and mostly no figures at all,
  from the test's start, and its hours have none; the bridge sends the rate Timegrapher hears
  instead (`bph_heard`), so the back office can say what the watch beats at. Such a test
  measures nothing: abandon it and start it again with the bench quiet. Before 1.2 such a
  test could show a rate that meant nothing. Since 1.1.0 the bridge makes sure of a rate it has
  reason to doubt before it holds it (see "Sure of the beat rate").
- **A new ending.** A stop the recorder's live check found that the saved sound does not
  show now ends a test as `stop_not_confirmed`: the watch still ran, and its run time is at
  least that. The bridge has known it since 0.9.1, and the console says it in words.

## Read from Bench

Leave the bridge running on the bench computer:

```
bench-bridge run
```

It asks the shop's server for work every couple of seconds; the server never calls it. When
staff ask for a reading of a watch in the back office, the bridge picks the request up, says
which watch it is for, listens for 80 seconds and posts the reading. Put the watch on the
stand, dial up, before asking, and keep the bench quiet while it listens.

- **Start it at sign-in:** `bench-bridge autostart on` puts one small file in this Windows
  user's own Startup folder, which opens the bridge in a minimized window each time that user
  signs in. `bench-bridge autostart off` removes it. No service, nothing installed, no
  administrator rights.
- **Stop it:** close its window, or press Ctrl+C in it.
- **One bridge at a time.** A second `run` refuses to start, and `read` and `clock` refuse
  while `run` is running, as does setup's offer to measure the clock: two recorders on one
  microphone would spoil both takes.
- **The live view:** while it listens, the bridge has Timegrapher keep its live file in the
  take's folder and sends what it holds with each "still listening" call, about once a
  second: the beats of the last 30 seconds (when each came, and how early or late against a
  clock at the beat rate) and the running rate, amplitude and beat error, with the share of
  the beats whose sound clipped where Timegrapher notes one. Numbers only. They
  are a view on the microphone's own clock; the reading that is stored still comes from
  Timegrapher's report after the take. Sound never leaves this computer. A running figure
  outside what the server keeps (an amplitude past 400 degrees, read with too high a lift
  angle, say) is left out, never moved to the bound, here and in a Power Reserve Test's
  summary: the server drops a whole view or summary that holds one.
- **Its microphone is set** (1.0.0) for the watch in the first seconds, and where that changed
  anything the 80 seconds start again (see "Sound that clips"). The live view says nothing of
  clipping until that is done.
- **Cancel:** when staff cancel a request the bridge stops listening within a couple of
  seconds and nothing is stored.
- **A recording that breaks off** (1.1.0) starts again by itself, three times at most. Whoever
  asked waits a little longer and gets the reading (see "When a recording breaks off").
- **A microphone that is not there** (0.9.7): when Timegrapher stops with an error and its list
  of microphones no longer holds the stand's, an empty list included, the server is told
  `microphone_missing` rather than `timegrapher_failed`, and the console names the stand and
  says to check that its microphone is plugged in, in the USB port it was set up on. A USB microphone in another port can be a
  new microphone to Windows, with a new id: put it back, or set the stand on it again
  (`bench-bridge stations set`). A stand on the default input is missing only when Timegrapher
  lists no input at all, and when the list cannot be had nobody can tell, so the failure stays
  `timegrapher_failed`. Only an error asks: a take that runs out of time stays `timed_out`, and
  a recording played in place of the microphone (`--file`) never asks.
- **If the server cannot be reached** the bridge says so once and keeps trying. A reading
  taken meanwhile is kept and sent by itself when the server answers again. The same holds
  for a redirect, and for a 404 page that is not the server's own (its host's, while the
  server is down or being restored): neither says anything about the reading.
- **If the bench's token is revoked** the bridge says so, asks again for about ten minutes
  (a server whose database is being restored refuses the token for a moment too), and then
  stops; refused when `run` starts, it stops at once. If the bench is still listed in the
  back office its token was replaced: run setup with its New token. If it was revoked, add
  it again there and run setup.

A request tells the bridge which watch the reading is for and nothing else that matters: the
position and the length are this bench's own settings, and the bridge checks every request
against its own list of positions and its own bounds (20 to 120 seconds) before it starts
Timegrapher. Nothing else in a request reaches Timegrapher's command line.

## Power Reserve Tests

With the bridge running, staff start a Power Reserve Test in the back office for one of this
bench's stations. The bridge picks it up and starts Timegrapher's recorder in power reserve
mode, which records until the watch stops (the last beat before 10 minutes with none) or 80
hours pass.

- **The first 45 seconds.** A test starts with one ordinary 45 second take on Auto, in a
  folder of its own beside the run (`NAME.bridge\first-read`), and the recorder starts when
  it ends, with `--bph` at the beat rate that take found: Timegrapher then holds that rate for
  the whole run. On Auto, noise at the bench, such as loud voices, could make the recorder
  lock another rate and end the test "stopped" while the watch still ran (Timegrapher issue
  #2496). A rate held wrong would spoil the whole run, so a first read that heard no regular
  beat, or heard only 72,000 bph (what a timing microphone's own 1 kHz line reads as with no
  watch on the stand, Timegrapher #2112), gives none, and nothing is recorded without one. The
  stand's microphone is set as they begin (1.0.0), which can start them again, and stays as it is
  then for the whole test. A first read whose sound clips all the same says so in the bridge's
  window (see "Sound that clips"), and the test records. While the first read listens its latest
  figures are sent. The run time
  counts from the recorder's first beat, about a minute after the start. Keep the bench quiet
  in those first 45 seconds: with Open Timegrapher 1.2 a test held at a rate the watch does not
  beat at shows no figures at all, and is started again (see "Moving to Open Timegrapher 1.2").
- **Sure of the beat rate** (1.1.0). One loud noise in the first ten seconds of a first read, a
  door or a dropped tool, can make Timegrapher name a rate the watch does not beat at (1.2.0 read
  a 28,800 bph watch as 14,400 bph, or 12,000), or hear no watch where one runs. So a rate is held
  at once only where the read measured the watch whole, with an amplitude, at more than 18,000 bph.
  Any other is looked into first, in the sound of that same take. This opens no microphone, takes
  a few seconds, lets the other stands' recordings go first, and needs Timegrapher 1.1.0 or later,
  which can cut a recording: with an older one a watch that was measured whole is taken at its word.
- **In the same sound** the bridge leaves out the first 10 seconds, then the first 20, until the
  watch is measured whole. What it has then can still be too low a rate: noises make a watch read
  as a slower one (1.2.0 read 21,600 bph as 14,400 with a knock in each of the three places, as
  while the next stands are being loaded), and so does one side far quieter than the other, even
  with an amplitude. So a rate of 18,000 bph or less, and one with no amplitude, is also read at
  twice that and at one and a half times it. Where 93 of 100 beats of the faster rate are there,
  with the same seconds a day, that one takes its place and is looked on from in the same way, until
  none faster is found: a 36,000 bph watch has all the beats of 24,000 bph and of 18,000 too. A
  noise can hide some of them, so where only 60 to 93 are found it is read once more from the 20th
  second (up to 36,000 bph: hardly any watch beats faster). Where there are fewer, the first one is
  held if the watch was measured whole at it. On some watches Timegrapher never finds an amplitude:
  there one rate from all three places, with the same seconds a day, is enough from 18,000 bph on.
- **A rate counts as none** without seconds a day, with fewer than 80 of 100 beats it makes, or,
  below 18,000 bph, with more than 1,000 seconds a day. That is what a noise names. So does any rate
  where a faster one can still be the watch's: only 60 to 93 of 100 of its beats were found in either
  place, or one of these reads failed, or they took longer than five minutes. But not where
  Timegrapher itself named 18,000 bph or more and measured the watch whole, which is taken at its
  word as before 1.1.0: many older ones do beat at 18,000, and noises give them some of the beats
  of 36,000 bph too.
- **A slow one is held only when it is sure.** Few watches beat slower than 18,000 bph, and a faster
  one is read so, every time, with noises about it or with one side hardly heard. So below 18,000
  bph the watch must have been measured whole, with an amplitude of 150 degrees or more, as one that
  is wound up has. If not, that listen gave no rate, however often it is the same one.
- **A second listen.** Where the sound settles nothing, the bridge listens for another 45 seconds,
  in a new take, and a third time where those two differ. What two of them agree on is the answer: a
  beat rate, which is then held, or none, and the test fails as `no_rate`. An empty stand is
  therefore said after about a minute and a half, and a test started at a bench that stays noisy
  ends so too: start it again with the bench quiet. The window says each time why it listens again.
- **What it cannot tell** is whose watch it heard: one on the next stand that is as loud at this
  microphone as its own can be the one that is named. Nor does it find the beats of a side that is
  hardly heard, about a sixth as loud as the other or less. Such a watch is held at no rate, and a
  test that keeps ending so wants the watch seated again, so that both its sides reach the
  microphone. Two kinds are held at half their rate all the same, as before 1.1.0. One of 36,000 bph
  is held at 18,000, where many watches do beat. And one that swings 180 degrees or less is measured
  whole at half its rate, with twice its amplitude, just as a slow watch that is wound up would be:
  a 28,800 bph one at 150 degrees shows 14,400 bph and 300 degrees. So where a test shows half the
  rate its watch has, seat the watch again and start another.
- **A station** is one stand and its microphone. `setup` names the stand on the bench's
  microphone ("Stand 1" by default) and the position it holds the watch in. The bridge reports
  its stations to the server when it starts; which microphone a station is never leaves this
  computer. If the server cannot take them then (no answer, a moment's trouble), they are sent
  again every minute and the tests come on once it does. Whatever becomes of the report, the
  tests already recording on this computer are watched: their figures, Stop and Abandon, and
  their results. More stands are added with `bench-bridge stations` (below).
- **Several at once.** The bridge can run one recorder a station, side by side, and tells the
  server so. The server decides: it hands a bench one job at a time until the shop allows
  more than one on that bench (starting a recorder asks every input what it supports, which
  can disturb a recording in progress, so try it with your microphones first). Read from
  Bench always listens on the first station's microphone.
- **The bench stays online.** The recorder is its own process, so `run` goes on asking for
  work. At the pace the server sets (`summary_every_s` in its hello; 30 seconds when it sets
  none) it sends the run's latest reading and the trend of the run so far (numbers only,
  never sound), and when the recorder ends it posts Timegrapher's power-reserve document: how
  long the watch ran, how the run ended, each hour's rate, amplitude and beat error, and the
  beat rate the run was read at.
- **The run's own trend.** Timegrapher's live file keeps about a reading a second, but not
  evenly over a long run, so the bridge keeps the run's own trend beside it (`trend.json` in
  the run's `.bridge` folder), folded from the live file every half second by a thread of its
  own: a little over the last hour (65 minutes) as one point every 15 seconds and the whole
  run as one point every 15 minutes. A point is the median of the readings Timegrapher gave
  in that stretch, and needs enough of them (five readings for a quarter minute's figure, a
  third of its quarter minutes for a quarter hour's). A quarter minute's beat error is the
  median of its readings from the unlock when it has five of them, and from the drop only
  when it has not, never one median over both. A stretch with too few readings leaves no
  point, and nothing is filled in. The trend is kept on disk, so it carries on when the
  bridge is stopped and started again. It is sent only to a server that says it draws it
  (`run_trend`, in its hello and in its answer to every summary); any other is sent
  Timegrapher's own list. `bridge.log` says once when a run's own trend is not sent.
- **A result the server keeps.** A figure outside what the server keeps (an hour's rate past
  9,999 s/d, say) is left out of the result, never moved to the bound, and `bridge.log` says
  how many; `record.json` keeps them. A result refused all the same is reported as
  `result_refused`, and the console says where the recording is. The server keeps nothing of
  that test, so its two folders are kept until you delete them, whatever `keep_run_days`
  says, and `bench-bridge status` lists them. Once the cause is put right (an update of the
  bridge, or of the server), `bench-bridge resend` sends the result again, read afresh from
  what the recorder printed. A server that takes it keeps the test, and its folders then go
  `keep_run_days` after that, as for any posted result; refused again, it stays kept and the
  console says why. `run` never sends such a result again by itself.
- **A file held for a moment.** A run's files are read and replaced on every round, and
  another program (a virus scanner, a backup) can hold one for an instant. That is that
  round's trouble only: a state that could not be kept is kept on a later round, a finished
  run's result that could not be read is read again for up to ten minutes before it is given
  up, and the log says so once.
- **It survives a restart.** The recorder keeps going if the bridge is closed, and the next
  `run` finds it from its state file and posts its result. The same holds when the server
  cannot be reached: the result is kept and sent when it answers.
- **No test is left open by a lost answer.** A failure the server could not be told of at
  once is kept in `unsent_fails.json` as well as in memory, so a restart loses none. At its
  start, and after every time the server could not be reached, the bridge asks which tests
  the server has open on this bench, and fails (`no_record`) any this computer has no record
  of and was never handed: one the server would otherwise keep running while the bench took
  no other job. A test with a state file here is never failed that way, and neither is one
  this computer was handed (`handed.json`: one with no state file is said in the window and
  left for a person). A runs folder it cannot see or list is "cannot tell", and it asks
  again later.
- **Stopping a test early.** With Timegrapher 1.1.0 or later the bridge starts each run's
  recorder with its own stop file (`record --stop-file`) and says in every summary that the
  run can be stopped. When staff stop the test the server says so in the answer to the next
  summary, the bridge makes the file, and Timegrapher ends the recording "by hand", reads the
  hours so far and the bridge posts that result as for any other ending. The bridge reads
  `timegrapher record --help` once to know whether its Timegrapher can; with 1.0.1 a run
  still ends by itself. Since 0.9.8 the bridge makes the file only once the recorder records
  (its live file is there): Timegrapher refuses a stop file that is already there when it
  starts, so one made just after the recorder was started, on a busy computer, ended the test
  with no result. A stop asked before then waits for a later summary.
- **A test that breaks off in its first ten minutes** (1.1.0) starts over by itself, from its
  first 45 seconds, five times at most. One that has recorded for longer ends with no result
  (see "When a recording breaks off").
- **Abandoning a test** in the back office ends a run with no result; the bridge ends the
  recorder at its next word and the sound stays on this computer. A new test on the same stand
  starts only once the abandoned one has ended, whatever that one was doing (1.1.0).
- **Keep the computer awake and on.** While a recorder runs the bridge asks Windows not to
  sleep. It cannot stop a forced restart, so set Windows' active hours, or pause updates,
  while a run goes.
- **Room for the sound.** An 80 hour run writes up to 27.6 GB of sound (0.35 GB an hour). The
  bridge refuses a run with less than 30 GB free where runs are kept,
  `%LOCALAPPDATA%\bench-bridge\runs` unless `setup --runs-dir` names another drive (kept as a
  full path; setup refuses to move the runs while a test records); with another run recording
  it also keeps the room that run may still write. A run's sound is deleted 14 days after its
  result was posted (`keep_run_days`); the result stays with the server. A run whose result
  the server refused is kept until you delete it.
- **Why a run did not happen**, as the bridge tells the server: `disk_full` (too little
  room), `no_station` (this computer has no such station), `microphone_missing` (0.9.7: the
  first read stopped with an error and Timegrapher no longer lists the station's microphone),
  `sound_crashed` (1.1.0: Windows' sound crashed, which ended the recording), `recorder_ended`
  (the recorder ended with no result), `bad_request` (a value outside the bridge's own bounds).

### Stations: `bench-bridge stations`

```
bench-bridge stations                                   # list them, and the microphones Timegrapher sees
bench-bridge stations add "Stand 2"                     # by hand: it listens when you say, then asks which
bench-bridge stations add "Stand 2" --device <id> --position CU
bench-bridge stations set stand-1                       # by hand: put Stand 1 on the microphone you pick
bench-bridge stations set "Stand 2" --device <id> --position CL
bench-bridge stations check                             # what each stand's microphone hears, now
bench-bridge stations remove stand-2                    # by its key or its name, as set takes it
```

Each stand needs its own microphone (two stands on one microphone would hear one watch, so the
bridge refuses it). Run by hand without `--device`, `add` and `set` list every microphone no
other stand has, wait for you to put the watch on the stand being set up (and none on the
others) and press Enter, then listen to them all for 20 seconds at once and list what each
hears ("a watch, 28,800 bph, 290 degrees" or "no watch"), so two microphones of one make, which
Windows names alike, are told apart by where the watch is. Type the number of the one that hears
the watch, or press Enter to listen again. `check` listens to every stand's microphone the same
way, at once, for a look before a test. Listening needs the microphones, so close the running
bridge first; each short take is deleted after. These only listen: they say where the sound
clips and set no level.

Close Timegrapher's own app (Open Timegrapher, from 1.2.0) while tests run, or any other
program that listens to a stand's microphone: a recording that starts on a microphone another
program is already listening to begins with "the computer fell behind reading this input" and
a break at its very start.

The first station is where Read from Bench listens; `set` can move it to another microphone
(which is then the bench's own, for Read from Bench and `clock` too), `setup` moves it with the
bench's own microphone, and it is never removed.
A station with a run going is neither changed nor removed. A station left on "the default
input" follows Windows' choice of default, which can change when a microphone is plugged in, so
`run` checks again when it starts: while two stations are on one microphone it leaves the tests
off and says how to fix it (Read from Bench still works), and it says when a station's
microphone is not connected. A test already recording on this computer is still watched
meanwhile; one whose first read has ended starts recording only once each stand has its own
microphone and the bridge is started again, since a stand on "the default input" could record
another stand's watch. Start the bridge again after a change, so the server sees it.

## Sound that clips

A tick louder than the microphone's input can take has its top cut flat. That moves the drop,
so the amplitude and the beat error move and the rate does not, and turning the level down
afterwards repairs nothing already recorded (Timegrapher's user guide, chapter 3). Some USB
microphones have an automatic gain that is on again each time they get power, and it can turn a
watch up that far.

### The bridge sets the microphone

Since 1.0.0 the bridge sets the stand's microphone itself as a take begins: a Read from Bench, a
reading by hand, and a Power Reserve Test's first 45 seconds.

1. Its automatic gain is turned off, where it has one that is on. The bridge never turns one on.
2. Its level is turned down until the watch no longer clips: 12 dB at a time while the sound
   clips, and to a peak of 10 dB under full scale when it is only just short of it. For a watch
   that is then too quiet to time well it comes back up, never past the level the bridge found
   it at. A level that is right is left as it was, over a wide range.

It listens to the sound of the take itself, in the first 20 seconds, which Timegrapher leaves out
of its reading (the first half of a take shorter than 40). When it changed anything the take
starts again, a few seconds after it began, and is listened to once more: Timegrapher learns the
watch's sound from the first seconds, and can lose the watch when they are much louder than the
rest. So what is read was recorded at one level from beginning to end. A level that suits one
watch suits most, so most takes need nothing: they last as long as they ever did, and the
microphone is opened once. After three times the next take stands, whatever it sounds like.

- The window says what was changed: "Stand 1's microphone was set: level down 12 dB to 2 dB. The
  80 seconds start again." The log has a line for each take, changed or not.
- The level is Windows' own, the slider in the microphone's Properties, so it holds for every
  program on the computer, and it stays where the last watch left it. A reading that heard no
  watch puts it back where it was, unless someone has moved it since.
- A microphone too quiet for a watch from the start is not turned up: that is yours to do, on the
  same slider. Set by hand, the level is where the bridge finds it from then on.
- A stand on "the default input" is left as it is, since that can be a headset as well as the
  stand's microphone; `run` says so when it starts. Give the stand its own microphone
  (`bench-bridge stations set`) and it is set like the others. Since 1.2.0 it is set all the same
  where that can be no other microphone: where the default input is the only one plugged into USB,
  and no headset. A microphone built into the computer makes no difference.
- No microphone is touched while a Power Reserve Test records from it, or may: a test on a stand
  that is on "the default input" can be on any of them, so while it records none is set. The same
  goes for a test this computer has and cannot read, until nothing was written in its folder for
  ten minutes (`bench-bridge gain` says so). Nor is one touched while a recording is read in its
  place (`--file`), or by `clock`, `selftest` and `stations`.
- A bridge that is closed while it sets a test's microphone does not start that first read again
  when it is back. It is read with the change in it, and since 1.1.0 read or listened to again
  where that gave no sure beat rate.
- Where Windows will not show or change a microphone's controls the take goes on with it as it is,
  and the log says why.

`bench-bridge gain` shows each stand's microphone as it stands now, and the level it was found at
where the bridge has turned it down. `bench-bridge gain off` leaves them all as they are from then
on, and `bench-bridge gain on` sets them again. Start the bridge again after either.

### Where it clips all the same

A microphone can be too loud for a watch at the bottom of its range, or be left as it is. Since
0.9.9 the bridge says it, as "sound clipped on 67% of beats":

- after a reading, in its own line;
- beside what each microphone hears, when `stations` listens;
- after a Power Reserve Test's first 45 seconds, while starting it again costs a minute and not
  a day.

What counts is Timegrapher's own rule, its `clipped` condition: more than 1% of the beats. The
share is Timegrapher's too, and it is sent with the figures it belongs to (see "What it
sends"). When more than half the beats clipped the window also says where to look: the
microphone's level, and its automatic gain, which is the AGC box in the input's Properties in
Windows' Sound control panel where the microphone has one.

It is a warning and no more: the check or the test goes on and is posted as it was read.
`stations check` after a change shows whether it helped. What helps where the level cannot: the
watch seated another way on its stand, or a microphone that takes more.

## The computer's own sound effects

Windows, and the maker of a computer's sound hardware, can have programs of theirs work on the
sound of every microphone plugged into the computer, whoever made the microphone: noise
suppression, echo cancellation, an automatic gain, an equalizer. They are for calls. A watch's
tick is no voice, and nothing tells them that this microphone listens to a watch.

On one computer with Windows 11 both kinds were found, and looked at:

- **An add-on of the computer's maker** was on every microphone, and Windows' sound engine crashed
  at about one opening of a microphone in sixteen. With it taken off, none of 730 openings did it.
- **Windows' own noise suppression** was on as well. Of three watches timed with it on and off by
  turns, one read 4 to 5 seconds a day fast and 11 degrees high with it, and the others the same.

So since 1.2.0 the bridge turns them off on the stands' microphones, whoever made them: as `run`
starts, and again before each reading and test, before `clock` and before `stations check`, since a
maker's add-on can be put back when the computer starts or the microphone is plugged in.

1. What is on the microphone is written down first, so that it can be put back as it was.
2. The microphone's "Audio enhancements" are turned off, as in Windows' own sound settings.
3. An add-on attached to the microphone is taken off it: turned off in the settings, it is loaded
   into Windows' sound engine all the same. The microphone is switched off meanwhile, for a tenth of
   a second, since Windows reads what is attached to a microphone as it comes on. It keeps its level
   and its place as the default input. A program that is recording from it just then loses it.

The window says what was turned off. Nearly every take finds nothing to do, which costs it a small
part of a second.

- It is done to the stands' microphones, and to nothing else: no other input, no speaker. A stand on
  "the default input" is left as it is, unless there is no other it could be, as for its level.
- Never to a microphone a Power Reserve Test records from, or may, nor while a recording is read in
  its place (`--file`).
- It needs no administrator. Where Windows refuses, the reading goes on with the microphone as it is,
  and the window says once to turn its Audio enhancements off by hand.
- A computer that loses its power in that tenth of a second can come back with the microphone
  switched off. The bridge switches it on again as it starts.

`bench-bridge effects` shows what is on each stand's microphone, and what the bridge turned off.
`bench-bridge effects back` puts all of that back as it was and leaves it so, and `bench-bridge
effects off` turns it off again. Close the running bridge before either.

## This computer's own clock

Timegrapher finds out how fast the microphone's clock runs and corrects the rate for it, by the USB
lines it hears in the sound or by the correction `bench-bridge clock` measured. Both compare the
microphone with the computer, and a computer's clock is off too, by some parts per million. 10 of
them are 0.9 seconds a day on every rate, whichever watch and whichever microphone. That Windows
sets the time from the internet does not help: the clock runs as fast as before in between. One
bench computer's ran 11.9 ppm fast, and every corrected rate read 1.0 s/d low there.

Since 1.2.0 the bridge learns how fast it runs, with nobody doing anything. While `run` waits for
work it reads the server's public health answer every 20 seconds, which says what time it is there,
and sees over the hours how far this computer gets ahead of it, or falls behind. A server's clock is
kept right by network time. After five hours of that, in one day or over several, it is known to a
fraction of a ppm, and from then on every corrected rate goes out with it added: a reading's, which
says so ("this computer's own clock 11.9 ppm fast"), and each hour's of a finished Power Reserve
Test. `bench-bridge status` says what is known.

- A rate Timegrapher could not correct for the microphone's clock is left as it is, an hour's too.
- The live view, and a test's running figures and trend, stay on the microphone's own clock.
- Until it is known, or where what was heard does not agree, rates go out as Timegrapher gave them.
- The clock of the USB port is taken to be the computer's own, as it is where the port belongs to
  the computer itself. A dock or an added card can have a USB controller with a clock of its own, and
  so can some of the ports of a desktop computer: plug the microphones into the computer, and into
  another port where a reading says `clock_sources_disagree`. Timegrapher says that once
  `bench-bridge clock` has measured the microphone and the two are more than 5 ppm apart. A
  measurement made with another microphone in that port does it too: then measure again.
- A correction typed into Timegrapher by hand is taken for one measured on this computer.
- The server's health answer has to give its time, as `timestamp`. With one that does not, nothing
  is learned and nothing changes.

## When a recording breaks off

A recording can end with an error in the middle: its microphone was pulled out or lost its power
for a moment, or Windows' own sound engine crashed. That engine (`audiodg.exe`) serves every
microphone on the computer, so when it crashes every recording ends at once, those of the tests on
the other stands too, and Windows starts it again by itself a moment later. On some computers it
happens now and then as a program opens a microphone, whichever program that is. It has been seen
where the sound maker's own add-on for microphones runs inside the engine, and it stopped once that
add-on was taken off them, which the bridge does since 1.2.0 (see "The computer's own sound
effects").

Since 1.1.0 the bridge starts again what broke off:

- **A reading** (Read from Bench, or by hand) is taken again after about ten seconds, three times
  at most. The 80 seconds start from the beginning, and only the take that ran to its end is read.
  The server goes on hearing from the bench, and a request cancelled meanwhile is called off.
- **A Power Reserve Test** starts over in its first ten minutes, from the 45 seconds in which its
  microphone is set, five times at most. Its run time counts from the recording that stood, so it
  is short by those minutes. A test that has recorded for longer ends with no result: Timegrapher
  prints none for a recording that ended with an error. Its sound stays in the test's folder.
- **One after the other.** A crash ends the tests on every stand. Four that started again at the
  same moment, two seconds after one, crashed the engine again, and so on until each had used up
  its five times. So after a recording broke off the bridge opens no microphone for ten seconds, in
  which other programs open theirs again, and then one at a time, five seconds apart. It always
  keeps those five seconds between two readings or tests: of two tests started together the second
  begins a few seconds after the first. Only `stations`, by hand, listens to all of them at once.
- **Not started again** is what would only fail again: a microphone that is not there (said as
  `microphone_missing`), a command line Timegrapher does not take, a recording played in place of
  the microphone (`--file`); nor a test staff were stopping.

The window says each time what happened: "Windows' sound crashed, which ended the recording. The
80 seconds start again in a moment." Windows notes such a crash in its own log (Event Viewer,
Windows Logs, Application: an Application Error naming `audiodg.exe`), and the bridge asks that log
for the times of the last day when a recording has broken off, and for nothing else in it. Where no
crash is there it says "The recording broke off." A server that knows the word is told
`sound_crashed` when the last try failed too; one from before it, `timegrapher_failed`.

## What the server is told of the microphones

Since 1.1.0 `run` tells the server how each stand's microphone stands, so that staff see from
their own desk why a stand hears nothing:

- whether it is there: plugged in, not found (not plugged in, or in another USB port, where it can
  count as a new microphone), or switched off in Windows; or that the stand listens to the default
  input;
- its level, and whether its automatic gain is on;
- how often Windows' sound engine crashed in the last day, and how long ago.

It asks Windows for the first two every half minute while it waits for work, which changes nothing
and opens no microphone, and sends them when something changed. One a Power Reserve Test records
from is not asked about; it stands as the test's first 45 seconds left it. A stand is named by its
key: which microphone it is stays on this computer. A server whose hello does not say
`"microphones": true` is told nothing, and Windows is then not asked.

## Take a reading by hand

Put the watch on the stand, dial up, and name its work order:

```
bench-bridge read 1234
```

If the order has more than one watch the bridge lists them and asks which is on the stand,
or you can say it: `bench-bridge read 1234 2`. It listens for 80 seconds, then posts the
reading, which the back office then shows for that watch.

Why 80 seconds: Timegrapher skips the first 20 while the watch settles, and gives the rate a
plus-or-minus only after 30 seconds of reading. A 40 second check would read 20 seconds and
leave the rate with none. 50 seconds is the least that gives one.

| Command | What it does |
|---|---|
| `bench-bridge setup` | Connect this computer to the shop's server |
| `bench-bridge run` | Stay running, take the readings staff ask for and run the Power Reserve Tests they start |
| `bench-bridge autostart on\|off\|status` | Start `run` when this Windows user signs in |
| `bench-bridge read ORDER [WATCH]` | One reading of one watch, posted. `--seconds N` (20 to 120) and `--position DU\|DD\|CU\|CD\|CL\|CR` change one check; `--lift DEG` (10 to 90) gives the lift angle, which otherwise comes from the server's record of the watch, or is Timegrapher's 52 when it has none |
| `bench-bridge resend` | Post any reading the server has not accepted yet, and send again the result of a Power Reserve Test the server refused, once the cause is put right |
| `bench-bridge selftest` | A synthetic recording through the whole chain. Posts nothing |
| `bench-bridge clock` | Measure the microphone's clock (20 minutes, once) |
| `bench-bridge stations [list\|add\|set\|check\|remove]` | This bench's stands and their microphones (see Stations above) |
| `bench-bridge gain [status\|on\|off]` | Each stand's microphone as it stands now, its level and its automatic gain; and whether the bridge sets them as a take begins (it does unless switched off, see "Sound that clips") |
| `bench-bridge effects [status\|off\|back]` | The sound effects this computer puts on each stand's microphone; and whether the bridge turns them off (it does unless they were put `back`, see "The computer's own sound effects") |
| `bench-bridge status` | What this bench is set up for, and what is known of this computer's own clock. `--check` also asks the server |
| `bench-bridge timegrapher [PATH]` | Which Timegrapher this bench runs, and whether it can stop a Power Reserve Test early. With the full path to another `timegrapher.exe`, it checks that program and uses it from now on; the token and everything else are kept. Restart the bridge afterwards |
| `bench-bridge --version` | The version, the copyright line and the licence notice |

Exit codes: 0 done; 1 failed; 2 something to choose or a wrong argument; 3 the reading was
taken and is kept, and the server has not accepted it yet (run `bench-bridge resend`).

`run` and `read` also take `--file RECORDING`, which reads a recording in place of the
microphone, and with it `--real-time`, which plays the recording back at its real speed.
Both are for trying the chain out with no microphone.

## What it keeps on this computer

| Where | What |
|---|---|
| `%APPDATA%\bench-bridge\settings.json` | The server's address, this bench's name, where Timegrapher is, the microphone, the check's length and position, and whether the bridge sets the stands' microphones and turns the sound effects on them off |
| `%APPDATA%\bench-bridge\token.bin` | The token, encrypted with Windows' own per-user protection. A copy of the file is useless to another user or computer |
| `%APPDATA%\bench-bridge\handed.json` | The Power Reserve Tests the server handed to this computer in the last 30 days, written the moment a claim's answer is read: the bridge never fails one of these itself |
| `%APPDATA%\bench-bridge\runs_folders.json` | The folders this computer has kept runs in, so one it cannot see for a moment (a drive unplugged, a share offline) is "cannot tell", never "no tests here" |
| `%LOCALAPPDATA%\bench-bridge\takes\` | Each take, with its sound, for 30 days. Sound never leaves this computer |
| `%LOCALAPPDATA%\bench-bridge\runs\` (or `--runs-dir`) | Each Power Reserve run: Timegrapher's own folder with its sound, and beside it `NAME.bridge\` with the state file, what the recorder printed, its live file and the first read's own folder `first-read`. Deleted 14 days after the result is posted; one whose result the server refused, only by you, or 14 days after `bench-bridge resend` gets its result taken |
| `%LOCALAPPDATA%\bench-bridge\outbox\` | Readings not yet accepted by the server |
| `%LOCALAPPDATA%\bench-bridge\refused\` | A reading the server will never accept, kept for a look |
| `%LOCALAPPDATA%\bench-bridge\install_id` | This install's own id, sent with every call of `run`, so the server names as this computer's only the tests it took |
| `%LOCALAPPDATA%\bench-bridge\levels.json` | For each microphone the bridge has turned down, the level it found it at and the one it left it at |
| `%LOCALAPPDATA%\bench-bridge\effects.json` | For each microphone the bridge has turned sound effects off on, what was there: `bench-bridge effects back` puts it back |
| `%LOCALAPPDATA%\bench-bridge\clock.json` | How far this computer's clock was ahead of the server's, for each ten minutes of the last 24 hours in which `run` waited for work |
| `%LOCALAPPDATA%\bench-bridge\unsent_fails.json` | A Power Reserve run's failure the server has not been told of yet (a start that failed, a recorder that ended with no result), sent on every round until it is, also after a restart |
| `%LOCALAPPDATA%\bench-bridge\bridge.log` | What the bridge did. Never the token |
| `%LOCALAPPDATA%\bench-bridge\bridge.lock` | The lock that keeps one bridge at a time. Windows lets go of it when the bridge ends, however it ends |
| `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\bench-bridge.cmd` | Only after `autostart on`: the one line that starts `run` at sign-in |

The token is never printed, never logged and never written into the settings file.

## What it sends

Ten calls, all started by the bridge, all with `Authorization: Bearer <token>`:

| Call | What for |
|---|---|
| `GET /api/v1/bench/hello` | Is the token accepted, and which bench and shop is this; and, asked again after the server could not be reached, which Power Reserve Tests the server has open on this bench, so one this computer has no record of is failed |
| `GET /api/v1/bench/orders/{number}/watches` | The watches on one open order: number, brand, model, movement, and the lift angle the server holds for the watch (or none) |
| `POST /api/v1/bench/readings` | One reading: rate, amplitude and beat error with each plus-or-minus Timegrapher gave, the position, the length, the beat rate, the lift angle and whether it was the default, whether the rate was corrected for the microphone's clock and by what, Timegrapher's words for it and what was added for this computer's own clock (1.2.0), Timegrapher's conditions, the share of the beats whose sound clipped where it noted one (`clipped_fraction`, 0.9.9), and its version |
| `POST /api/v1/bench/requests/claim` | `run` only, every couple of seconds: is there a reading to take? It says this bench's position and length; the answer is nothing, or one request, with the lift angle to use (or none). Only a position, a number of seconds and a lift angle inside Timegrapher's range ever reach its command line; anything else is refused as a bad request |
| `POST /api/v1/bench/requests/{id}/progress` | `run` only, about once a second while Timegrapher listens: still listening, with the live view (up to 400 beats of three numbers each, and up to twelve running figures, among them the beat rate heard as Timegrapher gives it: `bph_measured`, which it works out from the rate, and `bph_heard`, the rate it names where it is not the one listened at; and `clipped_fraction`, the share of the beats whose sound clipped, where it notes one; only to a server that says it takes it). The answer says when staff cancelled |
| `POST /api/v1/bench/requests/{id}/fail` | `run` only: the reading could not be taken, or a Power Reserve run could not start or ended with no result, with one short code from a fixed list (never Timegrapher's own words) |
| `POST /api/v1/bench/stations` | `run` only, when it starts, to a server that takes Power Reserve Tests: this bench's stations, each a key, a name and a position, and that it can run several recorders at once; sent again every minute while the server could not take them. Every claim then says it runs tests |
| `POST /api/v1/bench/microphones` | `run` only, to a server whose hello says it takes them (1.1.0): for each station by its key a state (`ready`, `missing`, `disabled`, `default` or `unknown`), its microphone's level in dB and whether its automatic gain is on (each null where Windows gives none), how often Windows' sound engine crashed in the last day, and how many seconds ago it last did; when `run` starts, when something changed, and after the server could not be reached |
| `POST /api/v1/bench/runs/{id}/summary` | `run` only, at the server's pace (`summary_every_s` in the hello) while a recorder runs: the latest reading (with the beat rate heard, `bph_measured` and `bph_heard`, as on the live view: `bph_heard` says the rate held is not the watch's; and `clipped_fraction`, likewise), the share of the first read's beats that clipped where any worth noting did (`first_read_clipped_fraction`, 0.9.9; from a test that started over null where none did, since it may have sent one before, 1.1.0), and the trend: to a server that draws it, the run's own, the last 65 minutes (up to 260 points of four numbers, one a quarter minute) and the whole run (up to 330, one a quarter hour) with the seconds a point of each stands for; to any other, Timegrapher's own list (up to 300 points); and whether the run can be stopped early. The answer says when staff abandoned the run, or stopped it by hand |
| `POST /api/v1/bench/runs/{id}/result` | `run`, when a recorder ends: Timegrapher's power-reserve document, with the lift angle it used, its version and the beat rate, and since 0.9.9 the share of the beats whose sound clipped, in the first read (`first_read_clipped_fraction`), over the whole run (`clipped_fraction`) and in each hour (its own `clipped_fraction`), each only where there is one; and `resend`, for a result the server refused. Safe to send again |

Before each session it also reads the server's public `GET /api/health`, without the token,
and refuses a server that is not the copy this bench was set up for. Since 1.2.0 `run` reads it
again every 20 seconds while it waits for work, for the time it gives. A figure Timegrapher did
not give (no regular beat; no plus-or-minus on a short reading; from 1.2, no beat rate where
no watch was heard, and figures gone blank for a moment mid-run) is not sent, or goes as null
in a trend or an hour, and nothing is ever filled in or carried over from an earlier reading.
A server that does not know a field drops it. It never sends sound.

## Tests

```
python -m unittest discover -s tests
```

The tests use a stand-in for Timegrapher (`tests/fake_timegrapher.py`, which prints documents
written from Timegrapher's published contract, in the shapes of 1.0.1, 1.1.0 or 1.2.0 as
`FAKE_TG_VERSION` says) and a stand-in for the server. When the real
Timegrapher is on the computer (`TIMEGRAPHER_EXE`, or `timegrapher` on the PATH),
`tests/test_real_timegrapher.py` also runs it on a synthetic recording, so a change in what
Timegrapher prints shows up as a red test; one of its tests plays an 80 second recording at
its real speed and stops it, as a cancelled check is stopped, and another reads the live file
of a real take as it grows; another plays a 40 second recording back as a Power Reserve run and
reads its result; with Timegrapher 1.1.0 or later another stops a played-back run through its
stop file and reads its by-hand result; one reads an empty stand (quiet hiss the test writes),
which no first read may take a rate from; one plays a 21,600 bph recording held at 28,800,
which from 1.2.0 reads no rate and names the rate heard; two read a recording made far too loud
for its input, one as a check and one played back as a Power Reserve run, whose clipped share
must reach the reading, the live view, the hour and the result; and one asks for a take on a microphone
that is not there, which must say it is missing (it opens no microphone); one plays a
recording at its real speed while a made-up microphone is set: the bridge must be able to read
the take's sound while the program writes it, and to start the take again in the same folder;
and the last are first reads that need a second look: a loud noise in the first half second, or in
all three places the bridge reads from, one side far quieter, no amplitude, and a watch that truly
is slow. Each must end at the rate the watch beats at, or ask for another listen.
`tests/test_run.py` holds `run`, `tests/test_live.py` the live view, `tests/test_power_reserve.py`
the Power Reserve Tests, `tests/test_first_read.py` what settles a test's beat rate,
`tests/test_gain.py` the setting of the microphones, `tests/test_effects.py` the sound effects taken
off them, `tests/test_hostclock.py` what is learned of the computer's clock,
`tests/test_breaks_off.py` what starts again by itself, `tests/test_microphones.py` what the server
is told of the microphones and `tests/test_stand_in.py` the stand-in's own promises to the other
tests. No test touches a real microphone, or this computer's log:
`tests/fake_winmic.py` stands in for the program that asks Windows about one, with made-up ones,
and `tests/fake_wevtutil.py` for the one that reads the log.

## Licence

Copyright (C) 2026 Sitrell Tech LLC

This program is free software: you can redistribute it and/or modify it under the terms of
the GNU General Public License as published by the Free Software Foundation, either version
3 of the License, or (at your option) any later version.

This program is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY;
without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.
See the GNU General Public License for more details.

You should have received a copy of the GNU General Public License along with this program,
in the file `LICENSE`. If not, see <https://www.gnu.org/licenses/>.

`bench-bridge --version` prints the short form of this notice.

The bridge holds no Timegrapher code. Timegrapher is a separate program by its own author,
under its own licence; the bridge starts it as a separate program and reads the output it
documents.
