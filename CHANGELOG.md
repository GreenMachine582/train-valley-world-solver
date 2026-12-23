# Changelog

## [0.6.0](https://github.com/GreenMachine582/train-valley-world-solver/compare/v0.5.0...v0.6.0) (2026-12-23)


### Features

* **pipelines:** add grid-lab, the grid detector as one file to experiment on ([bcbc778](https://github.com/GreenMachine582/train-valley-world-solver/commit/bcbc7782ad003ed23e5fd96ba71063041fbb0ed2))
* **pipelines:** offer the grid and cell detectors as Vision Workbench pipelines ([2325a07](https://github.com/GreenMachine582/train-valley-world-solver/commit/2325a07eaa3a89ad4441831fd19ac67a8f605759))
* **pipelines:** retry unplaced frames when a tvw-cells session finishes ([35726d8](https://github.com/GreenMachine582/train-valley-world-solver/commit/35726d82ed6eca4aa6c9ed16777e67ccf02e2888))


### Bug Fixes

* **pipelines:** make the finish() test hold on Linux and move to workbench v0.7.0 ([6838b4b](https://github.com/GreenMachine582/train-valley-world-solver/commit/6838b4b36d9c4a2aa38e70c0b5f4eecb136e13a6))

## [0.5.0](https://github.com/GreenMachine582/train-valley-world-solver/compare/v0.4.0...v0.5.0) (2026-12-22)


### Features

* **perception:** draw each cell with its own linked or unlinked corners ([75e4b94](https://github.com/GreenMachine582/train-valley-world-solver/commit/75e4b94d01ad5cc13b36b3d845d2e94c623f544c))
* **studio:** label terrain, flags and ignore in the studio ([34a0cfe](https://github.com/GreenMachine582/train-valley-world-solver/commit/34a0cfe4881b872fff55dcdefd14c95d12e86089))

## [0.4.0](https://github.com/GreenMachine582/train-valley-world-solver/compare/v0.3.0...v0.4.0) (2026-12-22)


### Features

* **perception:** label and map cells by terrain, flags and ignore ([43598fa](https://github.com/GreenMachine582/train-valley-world-solver/commit/43598fab0687f9ac658cfa08a778ba22361ea520))
* **studio:** toggle the label overlay, hold R for the raw frame ([f22e88c](https://github.com/GreenMachine582/train-valley-world-solver/commit/f22e88c2419f9e7a696c07314c78977ad53c5dba))

## [0.3.0](https://github.com/GreenMachine582/train-valley-world-solver/compare/v0.2.0...v0.3.0) (2026-12-21)


### Features

* **perception:** add the board map file, merged from labels and detections ([2f1e22b](https://github.com/GreenMachine582/train-valley-world-solver/commit/2f1e22b547dbfb16a831123a996895ed4bfc2ab9))
* **perception:** classify board cells on the calibrated grid ([efcf0c8](https://github.com/GreenMachine582/train-valley-world-solver/commit/efcf0c8709aab6620e6dbf615fd4f36a9b1697d9))
* **studio:** add the board view and keep label slopes and the labeller ([ae05ac0](https://github.com/GreenMachine582/train-valley-world-solver/commit/ae05ac07069c5af257298530ed0303a9c44aab10))
* **studio:** add the label view with a mock API mode ([d9bc6d2](https://github.com/GreenMachine582/train-valley-world-solver/commit/d9bc6d29373798d227c5855a63e6e4d78df7a2ef))
* **studio:** add the pipeline inspector view ([edef31d](https://github.com/GreenMachine582/train-valley-world-solver/commit/edef31d16de54fbf2d84856416ffe44b31330ab5))
* **studio:** implement the studio API over the perception code ([d7fd0d1](https://github.com/GreenMachine582/train-valley-world-solver/commit/d7fd0d1ee71630d62455d2b3025f1c0cd663a396))
* **studio:** scaffold the perception studio app and its API contract ([6329adb](https://github.com/GreenMachine582/train-valley-world-solver/commit/6329adbbdda3e991e027b1dd87293577072d0a17))
* **studio:** show detector evaluation in the eval view ([14f6fdf](https://github.com/GreenMachine582/train-valley-world-solver/commit/14f6fdf02c908e93327a7cc997879de7a28d3f3e))


### Bug Fixes

* **perception:** sample cells in chunks past OpenCV's remap row limit ([374dfa6](https://github.com/GreenMachine582/train-valley-world-solver/commit/374dfa61081ba1d61f2ad2a1ec1219b17ffedd10))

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
