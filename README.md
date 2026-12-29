<p align="center">
  <img src="data/razpal.svg" width="96" alt="RazPal icon">
</p>

<h1 align="center">RazPal</h1>

<p align="center">
  Manage your Razer mouse on Linux and find the sensitivity you aim best with.
</p>

<p align="center">
  <img src="https://img.shields.io/badge/release-1.1.0-blue" alt="Release 1.1.0">
  <img src="https://img.shields.io/badge/license-GPL--3.0--or--later-green" alt="License GPL-3.0-or-later">
  <img src="https://img.shields.io/badge/made%20with-Claude-d97757" alt="Made with Claude">
</p>

![The Mouse page: red is lit and stands for 326 DPI](docs/screenshot-mouse.png)

## What it does

- **Shows which DPI each colour stands for.** Press the DPI button on the mouse and RazPal shows the colour and its DPI. Change the DPI of every colour.
- **Changes the polling rate** and measures how many reports a second your mouse really sends.
- **Finds your best DPI** with a series of aim tests, and applies it with one click.
- **Keeps your settings.** A small background service restores them when Polychromatic, OpenRazer or your desktop change them.
- **Sets the lights:** effect, colour and brightness.

## Supported systems

| System | Status |
|---|---|
| Ubuntu 24.04 and 26.04 | Package installed and tested on clean systems |
| Debian 12 and 13 | Same package. Debian has everything it needs, but it has not been tested there yet |
| CachyOS, Arch Linux | Built from source with `makepkg` |

RazPal can turn off pointer acceleration on KDE Plasma, GNOME and Cinnamon. Everything else works on any desktop.

## Supported mice

RazPal uses [OpenRazer](https://openrazer.github.io) and works with the mice it supports. What you can do depends on the mouse:

| Your mouse | DPI | Sensitivity test |
|---|---|---|
| Has DPI stages (Viper, Basilisk V3, DeathAdder V3, Cobra, Naga Pro and more) | One DPI per colour, up to 5 | Yes |
| One DPI (DeathAdder Elite, Basilisk V2, Mamba and more) | One value | Yes |
| Fixed DPI values (DeathAdder 3.5G) | Choose one of them | No |
| DPI not readable (Abyssus 2014) | No | No |

All 121 mice that OpenRazer knows were tested in simulation. If yours misbehaves in real life, please [open an issue](https://github.com/cyb3rl00m/razpal/issues) with its exact name.

## Install on Ubuntu and Debian

**1. Install OpenRazer.** On Ubuntu, use its own repository, because it supports more mice:

```bash
sudo add-apt-repository ppa:openrazer/stable
sudo apt update
sudo apt install openrazer-meta
```

On Debian, the last command is enough.

**2. Allow yourself to use the mouse, then restart the PC:**

```bash
sudo gpasswd -a $USER plugdev
```

**3. Install RazPal:**

```bash
wget https://github.com/cyb3rl00m/razpal/releases/download/v1.1.0/razpal_1.1.0_all.deb
sudo apt install ./razpal_1.1.0_all.deb
```

Or build the package yourself:

```bash
git clone https://github.com/cyb3rl00m/razpal
cd razpal
sh packaging/build-deb.sh
sudo apt install ./dist/razpal_1.1.0_all.deb
```

## Install on CachyOS and Arch Linux

**1. Install the headers of your kernel, then OpenRazer.** For the standard CachyOS kernel:

```bash
sudo pacman -S --needed linux-cachyos-headers openrazer-daemon
```

On Arch Linux the headers are `linux-headers`.

**2. Allow yourself to use the mouse, then restart the PC:**

```bash
sudo gpasswd -a $USER openrazer
```

**3. Build and install RazPal:**

```bash
git clone https://github.com/cyb3rl00m/razpal
cd razpal
makepkg -si
```

## How to use it

Start **RazPal** from your app menu, or type `razpal` in a terminal. The first start copies the DPI and polling rate your mouse has now, turns off your desktop's pointer acceleration, and turns on the background service. You can switch both off under **Overrule**.

### Mouse

- The picture and the title show the colour that is lit and its DPI.
- Move a slider or type a number to change the DPI of a colour. It is applied at once.
- Click a colour name to switch the mouse to it.
- If your mouse shows another colour than RazPal, click the small arrow next to the name and pick the right one.
- **Remove last** and **Add colour** set how many steps the DPI button goes through.
- Pick a polling rate, then move the mouse fast to measure the real one. High rates cost processor time. If games stutter, choose 1000 or 500.
- With several Razer mice, choose one at the bottom left. Each model keeps its own settings.

### Find my DPI

1. Choose **Desktop pointer** or **FPS aim**. For FPS, choose the game and enter your in-game sensitivity.
2. Press **Start the test**. It takes about 6 minutes. **Esc** stops it and restores your settings.
3. Swipe the mouse three times as far as is comfortable.
4. Play nine rounds. In each one you flick to targets, click small targets and follow a moving one. The speed changes every round and stays hidden, so it cannot influence you.
5. Read the result and press **Apply**. If your current DPI is already in the best range, RazPal tells you to keep it.

![An example result: the curve through all rounds and its top](docs/screenshot-test.png)

### Lights

Pick an effect, a colour and a brightness. RazPal does not touch the lights until you do. If OpenRGB also controls them, the last program to set them wins.

### Overrule

- **Keep my settings** runs the background service. It checks every 3 seconds, and every 30 seconds for wireless mice to spare the battery. The DPI button on the mouse keeps working.
- **Neutral desktop mouse settings** keeps pointer speed at 0 and acceleration off. On KDE this affects your Razer mouse only. On GNOME and Cinnamon it affects every mouse, but not touchpads.
- **Status** shows what works and what does not.

## How the best DPI is found

Flicking and precision are scored with Fitts' law (how hard the target was, divided by the time you needed) times your click accuracy. Tracking is scored by how close you stay to the target.

Five speeds from half to double your current DPI come first, in random order. Four more follow around the best one. RazPal then fits a curve through all rounds and takes its top. The fit also accounts for getting better or tired during the test. Rounds are noisy, so the result always comes with the range your best DPI most likely lies in.

## If something does not work

| Problem | What to do |
|---|---|
| "OpenRazer is not running" | `systemctl --user enable --now openrazer-daemon` |
| "No supported Razer mouse" | Check that you are in the right group (step 2 of the installation) and restart. Secure Boot can block the driver, see [OpenRazer's guide](https://github.com/openrazer/openrazer/wiki/Secure-Boot) |
| "Cannot read raw movement" | Same group as above, then restart |
| You want to see what was overruled | `journalctl --user -u razpal-guard` |

Settings are stored in `~/.config/razpal/config.json`.

## Remove

```bash
systemctl --user disable --now razpal-guard
```

Then `sudo apt remove razpal` on Ubuntu and Debian, or `sudo pacman -Rns razpal` on CachyOS and Arch Linux. RazPal does not turn your desktop's pointer acceleration back on. You can do that in its mouse settings.

## Build and test

```bash
python3 -m unittest discover tests
sh packaging/build-deb.sh
```

The tests need no mouse. The package ends up in `dist/`.

## License

[GPL-3.0-or-later](LICENSE). RazPal is not affiliated with or endorsed by Razer Inc.
