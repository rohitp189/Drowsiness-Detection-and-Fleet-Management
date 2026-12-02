# Drowsiness Detection and Fleet Management

Real-time driver fatigue monitoring with a webcam, plus a fleet dashboard for managers.

A native OpenCV window tracks the driver's eyes, mouth and head pose with MediaPipe Face Landmarker. It sounds a looping alarm when the eyes stay closed or the head drops, gives a softer warning for yawns, looking away and high PERCLOS, and saves every session to a database. A Streamlit app handles driver accounts, vehicles, journeys and the analytics.

![Live monitor: alert on the left, drowsy alarm on the right](docs/images/monitor.png)

<p align="center"><img src="docs/images/monitor_demo.gif" width="560" alt="Monitor calibrating, catching a blink, then raising the drowsy alarm"></p>

## Why a native window and not Streamlit for the video

Streamlit reruns the whole script on every click, so a webcam loop inside it ties up the page and is cut off by any click, which is why the old start and end buttons were fragile. It also sends every frame to the browser as a new image, which is slow. A native OpenCV window runs at the camera's full frame rate with no lag, takes keyboard shortcuts, and plays the alarm through the computer's speakers without browser autoplay limits.

Streamlit is still the right tool for the rest: login, forms, tables and charts. So the project uses both. The dashboard starts the monitor window for the driver's current journey, and the results show up in the dashboard when the window closes. The monitor also runs on its own from the command line.

## Features

- **Per-driver calibration.** The first 3 seconds learn the driver's normal eye opening and head position, so narrow eyes or a low camera do not cause false alarms.
- **Drowsiness alarm** when the eyes stay closed for 1.5 s, or the head nods 20° from its neutral pose for 1.5 s.
- **PERCLOS**, the share of the last 60 s with eyes closed, a standard fatigue measure in driver-monitoring research. A fatigue warning shows at 15%.
- **Yawn detection** that needs the mouth open for 1 s, so talking does not count.
- **Eyes-off-road** warning when the driver looks sideways for 2 s, and a **face lost** warning after 3 s.
- **Recorded video analysis**: upload a clip in the dashboard, or run `python -m drowsiness.monitor --video clip.mp4`.
- **Driver dashboard**: register, edit details, add or remove vehicles, plan journeys and start monitoring.
- **Trip report** as soon as a trip ends: monitored time, drowsy episodes, PERCLOS, yawns, head nods, a fatigue level with advice, each session's event timeline, and a CSV download. Every past trip has the same report under **My trips**.
- **Admin dashboard**: fleet charts (drowsy episodes per monitored hour by driver, weekly trend, event mix, driver risk table), each driver's details, vehicles and journeys, the trip report for any journey, and password resets.
- **Zero-setup database**: SQLite by default, MySQL with one setting.

| Driver trips | Session timeline |
|---|---|
| ![Driver trips page](docs/images/driver_trips.png) | ![Event timeline for one session](docs/images/session_timeline.png) |

![Fleet overview](docs/images/fleet_overview.png)

## How detection works

Each frame goes through MediaPipe Face Landmarker, which returns 478 face landmarks and a head pose matrix. From those:

| Signal | Measure | Fires when | Response |
|---|---|---|---|
| Eye closure | Eye aspect ratio (EAR) below 72% of the driver's calibrated open-eye EAR | Every closure is counted | Counted |
| Drowsy | Eyes closed continuously | 1.5 s | Looping alarm |
| PERCLOS | Share of the last 60 s with eyes closed | 15% or more | Warning |
| Yawn | Inner-mouth aspect ratio (MAR) above 0.6 | Held for 1 s | Warning |
| Head nod | Pitch more than 20° from calibrated neutral | Held for 1.5 s | Alarm |
| Eyes off road | Yaw more than 35° from calibrated neutral | Held for 2 s | Warning |
| Face lost | No face in view | 3 s | Warning |

The EAR formula is from Soukupová and Čech, *Real-Time Eye Blink Detection using Facial Landmarks* (2016). The thresholds are in `DetectorConfig` in [`drowsiness/detector.py`](drowsiness/detector.py). The detector uses hysteresis so a noisy reading near the threshold does not flicker, and counts each episode once, not once per frame.

The dashboard reports **rates per monitored hour** and **time-weighted PERCLOS**, because raw counts mostly measure how long someone drove.

## Honest limitations

- **No accuracy figure.** The detector has not been evaluated on a labelled drowsiness dataset, so this README does not claim one. The thresholds are common defaults from the literature, not tuned values.
- **What is tested:** 50 unit tests cover the geometry, every detector rule with scripted frame sequences, the database, the analytics and the auth helpers. The full video pipeline was also run on scripted test videos, where the closures, the drowsy alarm and the face-lost event fired at the expected times.
- **Conditions matter.** Very low light, strong backlight, sunglasses and steep camera angles reduce landmark quality. Infrared cameras are what production systems use at night.
- **Demo data is synthetic.** `python -m drowsiness.manage seed-demo` fills the database with made-up drivers and generated session numbers so the dashboard has something to show. The screenshots above use it. Real sessions come only from the monitor.
- **Risk levels are a simple rule** (shown under the table in the app), not a validated score.
- **The dashboard and the camera must be on the same computer**, because the monitor window opens where the Streamlit server runs.
- This is a portfolio project, not a certified safety device.

## Run it on Windows

You need **Windows 10 or 11**, **64-bit Python 3.10, 3.11 or 3.12** and a webcam. All commands are for **PowerShell**.

1. **Install Python** from [python.org](https://www.python.org/downloads/windows/) if you do not have it. Tick **Add python.exe to PATH** in the installer. Check it:

   ```powershell
   py --version
   ```

2. **Open the project folder** (download the ZIP from GitHub and extract it, or `git clone https://github.com/rohitp189/Drowsiness-Detection-System.git`):

   ```powershell
   cd C:\path\to\Drowsiness-Detection-System
   ```

3. **Create and activate a virtual environment:**

   ```powershell
   py -3.12 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```

   If PowerShell says running scripts is disabled, run this once and try again:

   ```powershell
   Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
   ```

   In **Command Prompt** (cmd) instead of PowerShell, activate with `.venv\Scripts\activate.bat`.

   Your prompt now starts with `(.venv)`. Always install into this environment, not your system Python.

4. **Install the packages:**

   ```powershell
   python -m pip install --upgrade pip
   python -m pip install -r requirements.txt
   ```

5. **Try the live monitor on its own** (no account needed):

   ```powershell
   python -m drowsiness.monitor
   ```

   On the first run it downloads the face model (about 4 MB) into `models\`. Look at the camera with your eyes open for 3 seconds while it calibrates. Close your eyes for 2 seconds to hear the alarm. Press **Q** to finish and see the session summary. **R** recalibrates and **M** mutes.

6. **Create accounts.** Either load the demo data (an admin, six drivers and synthetic sessions):

   ```powershell
   python -m drowsiness.manage seed-demo
   ```

   Demo logins: `admin` / `Admin@123`, and drivers such as `arjun` / `Driver@123`.

   Or start clean with just your own admin account:

   ```powershell
   python -m drowsiness.manage create-admin
   ```

7. **Start the dashboard:**

   ```powershell
   streamlit run app.py
   ```

   It opens at http://localhost:8501. Log in as a driver, add a vehicle on **Profile & vehicles** if needed, create a journey on **Drive**, then press **Start monitoring**. The camera window opens; press **Q** in it when you are done and the session appears on the page.

Next time you only need steps 2, 3 (just the `Activate.ps1` line) and 7.

### Optional settings

- **Use MySQL instead of SQLite:** `pip install mysql-connector-python`, create an empty database, copy `.env.example` to `.env`, and set `DATABASE_URL=mysql+mysqlconnector://user:password@localhost:3306/drowsiness_detection`. Tables are created on first run. `.env` is ignored by git, so your password stays on your PC.
- **Face model download blocked?** Download [face_landmarker.task](https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task) in a browser and save it as `models\face_landmarker.task`.
- **Reset a password:** `python -m drowsiness.manage reset-password USERNAME`, or as admin on the **Drivers** page.

### Monitor options

```powershell
python -m drowsiness.monitor --camera 1                 # use a second webcam
python -m drowsiness.monitor --no-sound                 # silent
python -m drowsiness.monitor --video drive.mp4          # analyse a recording
python -m drowsiness.monitor --record out.mp4           # save the annotated video
python -m drowsiness.monitor --output summary.json      # save the summary as JSON
python -m drowsiness.monitor --driver-id 1 --journey-id 3   # save to the database (the dashboard does this for you)
```

### Troubleshooting

| Problem | Fix |
|---|---|
| `Could not open camera 0` | Close Teams, Zoom or the Camera app. Check **Settings > Privacy & security > Camera > Let desktop apps access your camera**. Try `--camera 1`. |
| No sound | Check the volume and output device. The monitor prints `Sound disabled: ...` if it could not start audio; detection still works. |
| `No module named 'pip'` | You are using the system Python. Activate `.venv` first (step 3) and use `python -m pip`. If creating the venv fails, run `py -3.12 -m ensurepip --upgrade`. |
| `pip install mediapipe` fails | Use 64-bit Python 3.10 to 3.12 from python.org, not the Microsoft Store build. |
| Many false "eyes closed" alerts | Press **R** to recalibrate while looking ahead with eyes open, and light your face from the front. |

## Run the tests

```powershell
python -m pip install -r requirements-dev.txt
pytest
ruff check .
```

## Project structure

```
app.py                     Streamlit entry point (navigation by role)
drowsiness/
  detector.py              Drowsiness state machine: calibration, PERCLOS, events (no camera or UI code)
  geometry.py              EAR, MAR and head angles from landmarks
  landmarks.py             MediaPipe Face Landmarker wrapper and model download
  monitor.py               Native OpenCV monitor (command line entry point)
  overlay.py               On-screen HUD
  alarm.py                 Alarm and warning sounds (pygame)
  db.py                    SQLAlchemy schema and queries (SQLite or MySQL)
  analytics.py             Time-normalised metrics for the dashboard
  auth.py                  bcrypt hashing and input validation
  manage.py                create-admin, seed-demo, reset-password
  settings.py              Paths and settings from environment / .env
ui/
  auth_pages.py            Home, login, register, account
  driver_pages.py          Drive (journey + monitor), My trips, Profile & vehicles
  reports.py               Trip report and session cards
  admin_pages.py           Fleet overview, Drivers
  charts.py, common.py     Plotly figures and shared helpers
assets/                    Alarm sounds and home page image
tests/                     pytest suite
```

## What changed from version 1

- **Session statistics were random.** `save_statistics_to_db` stored `random.randint(...)` values instead of what the camera measured. Sessions now store the real counts and an event log.
- **The alarm never played.** `pygame` was imported but no sound was ever started. The alarm now loops while the driver is drowsy.
- **The session flow was fragile.** The webcam loop ran inside Streamlit, so any click cut it off, and **End Session** then saved the random numbers above instead of the counts that had been collected. Monitoring now runs in its own window and saves what it measured.
- **Eye closures were counted per frame**, so one blink at 30 FPS added several "closures". Each closure is now counted once.
- **The database password was hardcoded** in three files. Settings now come from a local `.env` file that git ignores.
- **"Forgot password" accepted a fixed code `1010`**, so anyone could reset any driver's password or look up usernames by email. It is replaced by an admin reset.
- **Absolute Windows paths and a 100 MB dlib model** made it hard to run anywhere else. MediaPipe installs with pip and uses a 4 MB model that downloads itself.
- **No database schema** was included. Tables are now created automatically, and SQLite works without installing a server.
- **Charts showed raw totals.** They now show rates per monitored hour and time-weighted PERCLOS.
- **A virtualenv was committed** to the repository. It is now ignored.
- Removed the made-up testimonials and the "deep learning" and "encryption" claims that the code did not back up.

## License

MIT. See [LICENSE](LICENSE).
