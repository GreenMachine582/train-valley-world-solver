"""The perception detectors as Vision Workbench pipelines (docs/pipelines.md).

Each module offers one ``pipeline`` object, named in the ``vision.pipelines`` entry points. They
need ``vision_workbench.contracts``, which the ``vision`` extra installs; nothing else in the
solver imports this package, so the solver runs without it. The detection is the solver's own:
these modules only translate its results, and add no thresholds.
"""
