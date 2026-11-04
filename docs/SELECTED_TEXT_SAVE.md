# Saving selected OCR text

In frozen-image review, select the OCR rows you want to keep and choose **Save selected text…**. The file picker asks where to save them. Only the selected row text is written, in UTF-8 with no added metadata or image pixels. Nothing is saved automatically, uploaded, or sent to another application.

Cancel leaves the destination unchanged. If the selection changes or the review closes while the picker is open, the save is discarded and must be requested again. Existing files use the picker’s overwrite confirmation. Writes use Qt’s temporary-file commit, with direct-write fallback disabled, so a failed write does not truncate the existing file. A folder that cannot support this operation produces an error instead.

Saving selected text does not execute Python or grant an extension access. The separate selected-text extension keeps its existing one-time code and text consent. The save control remains available when the Python extension runtime is unavailable.

Quick synthetic offscreen checks covered exact UTF-8 output, replacing a file, selection changes during the picker, cancellation, write failure and invalidation. Qt5 and Qt6 save paths were exercised. Native file-picker behavior on each OS has not been verified. No live capture or desktop input was used.
