# Fusion_TinySummit

English | [日本語](docs/jp/README.md)

TinySummit is an Autodesk Fusion add-in that turns your selected bodies into a mountain for a tiny climber to explore.

The climber walks across your model, uses a rope on steep slopes, and plants a flag at the summit. It has no practical purpose, but may cause spontaneous cries of “kawaii.”

**Your model is never modified.** The climber, flag, and other elements are temporary custom graphics that disappear when the climb ends.

![A time-compressed view of the climber walking, using a rope, and reaching the summit](docs/en/images/climbing-demo.gif)

*A time-compressed view of the climber walking, using a rope, and reaching the summit.*

---

## Installation

### Windows

1. Close Autodesk Fusion.
2. Download and extract the zip file.
3. Run `installer\install_Win.cmd` in the extracted folder.
4. Follow the prompts and enter `Y`.
5. The `TinySummit` folder is copied to `%APPDATA%\Autodesk\Autodesk Fusion 360\API\AddIns\TinySummit` and opened in Explorer.

### Mac

1. Close Autodesk Fusion.
2. Download and extract the zip file.
3. Double-click `installer/install_Mac.command` in the extracted folder.
4. If a warning prevents it from opening, dismiss the warning, open **System Settings → Privacy & Security**, and click **Open Anyway** for `install_Mac.command`. Click **Open** in the confirmation dialog to run it in Terminal.
5. Follow the prompts and enter `y`.
6. The `TinySummit` folder is copied to `~/Library/Application Support/Autodesk/Autodesk Fusion 360/API/AddIns/TinySummit` and opened in Finder.

After starting Fusion, run **TinySummit** from **Utilities → Add-Ins**. To uninstall, delete the copied `TinySummit` folder.

---

## Usage

1. Open a design in Fusion and choose **TinySummit** from the **Solid → Inspect** panel.

   ![TinySummit in the Inspect menu](docs/en/images/01-inspect-menu.png)

2. With **Mountain** selection active, click the surface of a solid body to use as your mountain. You can select multiple bodies. The climber starts at **the point clicked on the first body**.

   ![A body selected in the Mountain input](docs/en/images/02-select-body.png)

3. Click **Start Climbing**. Once the route is prepared, the climber starts walking toward the summit.

   ![The climber walking on the model](docs/en/images/03-climbing.png)

4. At the summit, the climber plants a flag and celebrates while the camera circles the peak. The elevation, climbing distance, and elapsed time are then displayed.

   ![A climber and flag at the summit of a model](docs/en/images/05-summit.png)

### Along the way

- On steep slopes of about 65° or more, the climber throws a rope and climbs, then takes a short rest.

  ![The climber using a rope on a steep slope](docs/en/images/04-rope.png)

- If multiple bodies are selected, the climber crosses gaps between them while hanging from a rope.
- The climber may stop for coffee.
- Random events include snowfall, encountering a bear, and finding flowers.
- If no route to the summit is found, the climber waves and the climb ends.

### During a climb

- Bodies other than those selected are temporarily hidden and restored afterward.
- The camera follows the climber from the side and returns to the original view afterward.

### Stopping early

The climb stops and cleans up if you select something on screen, run another command, switch or close the document, or delete a selected mountain body. Running TinySummit again stops the current climb and starts a new one.

---

## How it works

The selected bodies are meshed, and A* searches the mesh surface for a route from the starting point to the highest point. The route takes slope, descents, and overhangs into account. Steep sections use rope climbing, and gaps between bodies use an aerial rope.

The climber, flag, and ropes are drawn with Fusion custom graphics and updated every frame. In a Y-up modeling environment, +Y is treated as up.

---

## Notes

- Only solid bodies are supported; surface and mesh bodies are not.
- Complex models with many mesh triangles can take longer to prepare. If no route is found within the time limit, the climber waves and the climb ends.
- The route approximates the mesh surface, so the climber may appear slightly above or inside the model.

## Supported languages

The add-in follows Fusion's display language: English, Japanese, German, Spanish, French, Italian, Korean, Polish, Brazilian Portuguese, Simplified Chinese, Traditional Chinese, Turkish, Czech, Hungarian, and Russian.

## Tested environment

- Autodesk Fusion Ver2706.1.14
- Windows 11 Home 64-bit

## License

Apache License 2.0
