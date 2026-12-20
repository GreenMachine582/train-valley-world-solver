# Changelog

## [0.2.0](https://github.com/GreenMachine582/train-valley-world-solver/compare/v0.1.0...v0.2.0) (2026-12-20)


### Features

* **calibration:** retry failed registrations once more frames are placed ([dadfe97](https://github.com/GreenMachine582/train-valley-world-solver/commit/dadfe9738572ff202525e3e46b4a30ae8eb7d66c))
* **detect:** add tvw-detect calibrate ([0ef2db3](https://github.com/GreenMachine582/train-valley-world-solver/commit/0ef2db37db4324ceff32e730be5098e114df7746))
* **perception:** add board calibration across camera moves ([08a496d](https://github.com/GreenMachine582/train-valley-world-solver/commit/08a496dc9c52779f03a45ca0f5138fa0c079b323))
* **perception:** detect the build-mode grid lattice in saved frames ([172380e](https://github.com/GreenMachine582/train-valley-world-solver/commit/172380e401b1ed7ab7f7a7f21a1bb31043a30387))
* **perception:** gate grid acceptance on neighbour coverage and step ratio ([f3421ae](https://github.com/GreenMachine582/train-valley-world-solver/commit/f3421aee14dc3df4ffb0f191c698adf677d4ad46))

## 0.1.0 (2026-12-20)


### Features

* add the tvw_solver python package skeleton ([cb39e88](https://github.com/GreenMachine582/train-valley-world-solver/commit/cb39e88dfb6cc7c372d072370c567866ddfa780a))
* **capture:** add window discovery, screenshots and the tvw-recon CLI ([59f4750](https://github.com/GreenMachine582/train-valley-world-solver/commit/59f475086a0c9a104fbe41d6d2842f0bb25a304c))
* **recon:** add hotkey capture mode and record the game version's source ([914a5a5](https://github.com/GreenMachine582/train-valley-world-solver/commit/914a5a51fea85c09b245b67fdaa0491a58975916))


### Bug Fixes

* **capture:** find minimised windows that DWM reports as cloaked ([62316bf](https://github.com/GreenMachine582/train-valley-world-solver/commit/62316bfee82b7f59079e76a2c625e2483b0ef360))
* read the package version from __init__.py so release PRs keep uv.lock valid ([f2f926e](https://github.com/GreenMachine582/train-valley-world-solver/commit/f2f926e985714150912928c6e55eb44d69e52481))
