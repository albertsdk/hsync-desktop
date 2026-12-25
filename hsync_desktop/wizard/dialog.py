# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""The setup wizard dialog: shell, navigation, draft and apply."""

from __future__ import annotations

from collections.abc import Callable
from typing import cast

from PySide6.QtCore import QSettings, QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QShowEvent
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from hsync_desktop.app_settings import app_settings
from hsync_desktop.config import (
    DEFAULT_BUCKET,
    DEFAULT_DELETION_POLICY,
    DEFAULT_GROUP,
    DEFAULT_MIN_FREE_DISK_SPACE,
    DEFAULT_P2P_RENDEZVOUS_TRANSPORT,
    DEFAULT_START_AT_LOGIN,
    DEFAULT_SYNC_DIRECTION,
    DELETION_POLICIES,
)
from hsync_desktop.credential_store_ui import warn_credential_store_unavailable
from hsync_desktop.crypto import CredentialStoreUnavailable, load_secret
from hsync_desktop.i18n import register_language_callback, tr, unregister_language_callback
from hsync_desktop.icons import icon, themed_icon
from hsync_desktop.widgets.dialogs import show_warning
from hsync_desktop.wizard import messages
from hsync_desktop.wizard.apply import apply_draft
from hsync_desktop.wizard.defaults import (
    default_share_name,
    generate_group_name,
    generate_password,
)
from hsync_desktop.wizard.model import (
    WizardDraft,
    WizardMode,
    infer_mode_from_settings,
    is_configured,
    load_draft,
    mark_completed,
    profile_for,
    save_draft,
)
from hsync_desktop.wizard.pages import (
    ConnectionPage,
    FolderPage,
    ModePage,
    ReviewPage,
    SuccessPage,
)
from hsync_desktop.wizard.stepper import StepIndicator
from hsync_desktop.wizard.validation import (
    STEP_CONNECTION,
    STEP_FOLDER,
    STEP_REVIEW,
    validate_share_owner,
    validate_step,
)
from hsync_desktop.wizard.widgets import InlineError, PrimaryButton, set_field_error

__all__ = ["SetupWizard"]

_SUCCESS_INDEX = 4

# The opening size; the first show grows its height to the tallest page.
_DEFAULT_SIZE = QSize(740, 620)
# Each page asks its question; the step name is already the stepper's
# highlighted label, and repeating it as the title said the same thing twice.
_PAGE_TITLE_KEYS = (
    "wizard.heading.mode",
    "wizard.heading.folder",
    "wizard.heading.connection",
    "wizard.heading.review",
)


class SetupWizard(QDialog):
    """Guided, re-runnable configuration assistant."""

    def __init__(
        self,
        parent: QWidget | None = None,
        settings: QSettings | None = None,
        *,
        folder_in_use: Callable[[str], bool] | None = None,
        p2p_bucket_in_use: Callable[[str], bool] | None = None,
        temporary_enabled: bool = True,
        temporary_reason: str = "",
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(tr("wizard.title"))
        self.setModal(True)
        self._settings = settings or app_settings()
        # Validators supplied by the window: a folder is owned by exactly one
        # share, and a Direct-mode share name by at most one share.
        self._folder_in_use = folder_in_use
        self._p2p_bucket_in_use = p2p_bucket_in_use
        self._draft = WizardDraft()
        self._step = 0
        self.applied = False
        self.start_requested = False
        self.temporary_requested = False
        self._temporary_enabled = temporary_enabled
        self._temporary_reason = temporary_reason
        self._min_free_mb = int(
            cast(
                int,
                self._settings.value("sync/min_free_disk_space", DEFAULT_MIN_FREE_DISK_SPACE, int),
            )
        )

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.timeout.connect(self._save_draft)

        self._build_ui()
        register_language_callback(self._retranslate)
        self._restore()

    def _on_temporary_requested(self) -> None:
        """Leave the wizard without saving a draft; the window opens the create flow."""
        self.temporary_requested = True
        self._save_timer.stop()
        self.reject()

    # ── construction ─────────────────────────────────────────────────────
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 16)
        layout.setSpacing(12)
        self._subtitle = QLabel()
        self._subtitle.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(self._subtitle)
        layout.addSpacing(8)
        self._stepper = StepIndicator(4)
        layout.addWidget(self._stepper)
        layout.addSpacing(8)

        self._page_title = QLabel()
        title_font = self._page_title.font()
        title_font.setBold(True)
        title_font.setPointSize(title_font.pointSize() + 2)
        self._page_title.setFont(title_font)
        layout.addWidget(self._page_title)

        self._stack = QStackedWidget()
        self.mode_page = ModePage()
        self.folder_page = FolderPage()
        self.connection_page = ConnectionPage(self._settings)
        self.review_page = ReviewPage()
        self.success_page = SuccessPage()
        self._pages = [self.mode_page, self.folder_page, self.connection_page, self.review_page]
        self.mode_page.temporary_requested.connect(self._on_temporary_requested)
        self.mode_page.set_temporary_capability(self._temporary_enabled, self._temporary_reason)
        for page in self._pages:
            page.changed.connect(self._schedule_save)
            self._stack.addWidget(page)
        self._stack.addWidget(self.success_page)
        # The pages must never be squeezed below their minimum: a short window
        # used to clip the mode cards' descriptions. Hosting the stack in a
        # frame-less scroll area lets the page scroll instead.
        self._stack_scroll = QScrollArea()
        self._stack_scroll.setWidgetResizable(True)
        self._stack_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._stack_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._stack_scroll.setWidget(self._stack)
        layout.addWidget(self._stack_scroll, 1)

        self._general_error = QLabel()
        self._general_error.setObjectName("inlineError")
        self._general_error.setWordWrap(True)
        self._general_error.setVisible(False)
        layout.addWidget(self._general_error)

        footer = QHBoxLayout()
        self._later = QPushButton()
        self._later.clicked.connect(self.reject)
        footer.addWidget(self._later)
        self._skip_defaults = QPushButton()
        self._skip_defaults.clicked.connect(self._on_skip_defaults)
        footer.addWidget(self._skip_defaults)
        footer.addStretch(1)
        self._back = QPushButton()
        self._back.setIcon(icon("go-previous"))
        self._back.clicked.connect(self._on_back)
        footer.addWidget(self._back)
        self._primary = PrimaryButton()
        self._primary.clicked.connect(self._on_primary)
        self._primary.setDefault(True)
        footer.addWidget(self._primary)
        layout.addLayout(footer)

        self.review_page.edit_requested.connect(self._set_step)
        self.success_page.start_requested.connect(self._on_start_syncing)
        self.success_page.dashboard_requested.connect(self.accept)

        self._retranslate()
        self._update_footer()
        self.setMinimumSize(640, 480)
        self.resize(_DEFAULT_SIZE)
        self._fitted_to_pages = False

    # ── draft lifecycle ──────────────────────────────────────────────────
    def _prefill_from_settings(self) -> None:
        d = self._draft
        s = self._settings
        d.local_path = str(s.value("path/local", "", str))
        d.bucket = str(s.value("sync/bucket", DEFAULT_BUCKET, str))
        d.server_url = str(s.value("connection/server_url", "", str))
        d.api_key = load_secret("connection/api_key", settings=s)
        d.p2p_group = str(s.value("p2p/group", DEFAULT_GROUP, str))
        d.p2p_key = load_secret("p2p/key", settings=s)
        d.rendezvous_server = str(s.value("p2p/rendezvous_server_endpoints", "", str))
        d.rendezvous_transport = str(
            s.value("p2p/rendezvous_transport", DEFAULT_P2P_RENDEZVOUS_TRANSPORT, str)
        )
        d.direction = str(s.value("sync/direction", DEFAULT_SYNC_DIRECTION, str))
        stored_policy = str(s.value("sync/deletion_policy", DEFAULT_DELETION_POLICY, str))
        # An unreadable stored value must not leak into the review labels.
        d.deletion_policy = (
            stored_policy if stored_policy in DELETION_POLICIES else DEFAULT_DELETION_POLICY
        )
        d.auto_sync = bool(s.value("sync/auto_sync", False, bool))
        d.start_at_login = bool(s.value("appearance/start_at_login", DEFAULT_START_AT_LOGIN, bool))

    def _restore(self) -> None:
        resumed = load_draft(self._settings)
        self._prefill_from_settings()
        if resumed is not None:
            draft, step = resumed
            self._draft = draft
            self._step = min(step, STEP_REVIEW)
        else:
            self._draft.mode = infer_mode_from_settings(self._settings)
            if self._draft.mode is not None:
                self._apply_mode_defaults(self._draft.mode)
        self._sync_pages()
        self._set_step(self._step)

    def _apply_mode_defaults(self, mode: WizardMode) -> None:
        profile = profile_for(mode)
        d = self._draft
        d.direction = profile.direction
        d.deletion_policy = profile.deletion_policy
        d.start_at_login = profile.start_at_login
        d.continuous = True
        if profile.p2p_enabled:
            if not d.p2p_group:
                d.p2p_group = generate_group_name(d.local_path)
            if not d.p2p_key:
                d.p2p_key = generate_password()

    def _sync_pages(self) -> None:
        self.mode_page.load(self._draft)
        self.folder_page.load(self._draft)
        self.connection_page.set_mode(self._draft.mode)
        self.connection_page.load(self._draft)
        self.review_page.load(self._draft)

    def _store_pages(self) -> None:
        for page in self._pages:
            page.store(self._draft)

    def _save_draft(self) -> None:
        if self.applied or self._step >= len(self._pages):
            return
        save_draft(self._settings, self._draft, self._step)

    def _schedule_save(self) -> None:
        self._save_timer.start(300)

    # ── navigation ───────────────────────────────────────────────────────
    def _set_step(self, step: int) -> None:
        self._step = max(0, min(step, len(self._pages)))
        self._stack.setCurrentIndex(self._step)
        self._stepper.set_current(self._step)
        success = self._step == _SUCCESS_INDEX
        # The final screen is a destination, not another step: drop the
        # progress header (subtitle, step index).
        self._subtitle.setVisible(not success)
        self._stepper.setVisible(not success)
        # The review summaries are rendered from the draft, so they must be
        # refreshed on entry: editing an earlier step otherwise left this page
        # (and its "Sync Type" line) showing the values from the last load.
        if self._step == STEP_REVIEW:
            self.review_page.load(self._draft)
        if self._step < len(_PAGE_TITLE_KEYS):
            self._page_title.setText(tr(_PAGE_TITLE_KEYS[self._step]))
            self._page_title.setVisible(True)
        else:
            self._page_title.setVisible(False)
        self._update_footer()
        if self._step < len(self._pages):
            self._pages[self._step].focus_first()

    def _update_footer(self) -> None:
        success = self._step == _SUCCESS_INDEX
        # "Do this later" only postpones a setup that has not happened yet; on a
        # configured app it would just close a wizard the user opened on purpose.
        self._later.setVisible(self._step == 0 and not is_configured(self._settings))
        self._skip_defaults.setVisible(self._step == STEP_CONNECTION)
        self._back.setVisible(0 < self._step < _SUCCESS_INDEX)
        self._primary.setVisible(not success)
        if self._step == STEP_REVIEW:
            self._primary.setText(tr("wizard.action.finish"))
            # Completion action: no directional arrow.
            self._primary.setTrailingIcon(QIcon())
        else:
            self._primary.setText(tr("wizard.action.continue"))
            self._primary.setTrailingIcon(themed_icon("go-next", "#FFFFFF"))

    def _on_back(self) -> None:
        self._store_pages()
        self._set_step(self._step - 1)

    def _on_skip_defaults(self) -> None:
        self._store_pages()
        profile = profile_for(self._draft.mode) if self._draft.mode else None
        if profile is not None:
            self._draft.continuous = True
            self.connection_page.load(self._draft)
        if self._validate_current():
            self._set_step(self._step + 1)

    def _on_primary(self) -> None:
        self._store_pages()
        if self._step == STEP_REVIEW:
            self._finish()
            return
        if not self._validate_current():
            return
        if self._step == 0 and self._draft.mode is not None:
            self._apply_mode_defaults(self._draft.mode)
            self._sync_pages()
        elif self._step == 1:
            self._derive_bucket_if_default()
            self.connection_page.load(self._draft)
        self._set_step(self._step + 1)

    def _derive_bucket_if_default(self) -> None:
        d = self._draft
        if d.local_path and d.bucket in ("", DEFAULT_BUCKET):
            d.bucket = default_share_name(d.local_path)

    def _validate_current(self) -> bool:
        """Validate the current step and render its issues."""
        return self._validate_step(self._step)

    def _validate_step(self, step: int) -> bool:
        """Validate *step*, focus its first error and show the rest."""
        self._general_error.setVisible(False)
        error_map: dict[str, tuple[QWidget, InlineError]] = {}
        for page in self._pages:
            error_map.update(page.field_error_targets())
        for field, error in error_map.values():
            set_field_error(field, error, "")
        issues = validate_step(
            self._draft,
            step,
            min_free_mb=self._min_free_mb,
            folder_in_use=self._folder_in_use,
            p2p_bucket_in_use=self._p2p_bucket_in_use,
        )
        blocked = step == STEP_CONNECTION and self.connection_page.blocks_progress()
        first_field = None
        general = ""
        for issue in issues:
            if issue.level != "error":
                continue
            target = error_map.get(issue.field)
            if target is not None:
                set_field_error(target[0], target[1], messages.issue_message(issue))
                first_field = first_field or target[0]
            else:
                general = general or messages.issue_message(issue)
        if general:
            self._general_error.setText(general)
            self._general_error.setVisible(True)
        if first_field is not None:
            first_field.setFocus()
        return not general and not any(i.level == "error" for i in issues) and not blocked

    def _finish(self) -> None:
        self._store_pages()
        if not self._validate_current():
            self._set_step(STEP_CONNECTION)
            return
        # A resumed draft reaches the review step without passing the folder step
        # again, so the one-folder-per-share rule is enforced at apply too.
        if not self._validate_step(STEP_FOLDER):
            self._set_step(STEP_FOLDER)
            return
        # Same for the share name: another Direct-mode share may have claimed it
        # since the draft was saved.
        if validate_share_owner(self._draft, self._p2p_bucket_in_use):
            self._set_step(STEP_CONNECTION)
            self._validate_step(STEP_CONNECTION)
            return
        try:
            result = apply_draft(self._settings, self._draft)
        except CredentialStoreUnavailable as exc:
            warn_credential_store_unavailable(self, exc)
            return
        if result.pin_error:
            message = (
                tr("wizard.error.pin_no_binary")
                if result.pin_error == "no_binary"
                else tr("wizard.error.pin_failed")
            )
            answer = QMessageBox.question(
                self,
                tr("wizard.title"),
                message,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if answer == QMessageBox.StandardButton.Yes:
                # The first apply already stored the secrets.
                result = apply_draft(self._settings, self._draft, pin=False)
            else:
                return
        if result.device_name_failed:
            show_warning(self, title=tr("wizard.title"), text=tr("warn.device_name_failed"))
        mark_completed(self._settings)
        self._settings.sync()
        self.applied = True
        self.success_page.load(self._draft)
        self._set_step(_SUCCESS_INDEX)

    def _on_start_syncing(self) -> None:
        self.start_requested = True
        self.accept()

    # ── i18n / teardown ──────────────────────────────────────────────────
    def _retranslate(self) -> None:
        self.setWindowTitle(tr("wizard.title"))
        self._subtitle.setText(tr("wizard.subtitle"))
        self._later.setText(tr("wizard.action.later"))
        self._skip_defaults.setText(tr("wizard.action.skip_defaults"))
        self._skip_defaults.setToolTip(tr("wizard.action.skip_defaults_tip"))
        self._back.setText(tr("wizard.action.back"))
        self._stepper.apply_translations()
        for page in (*self._pages, self.success_page):
            page.apply_translations()
        if self._step < len(_PAGE_TITLE_KEYS):
            self._page_title.setText(tr(_PAGE_TITLE_KEYS[self._step]))
        self._update_footer()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if not self._fitted_to_pages:
            self._fitted_to_pages = True
            # A size chosen before the first show (a caller, a test) wins.
            if self.size() == _DEFAULT_SIZE:
                self._fit_height_to_pages()

    def _fit_height_to_pages(self) -> None:
        """Grow once so the tallest page fits without scrolling, within the screen.

        The fixed 620 px opened the Purpose page with its last card behind a
        scroll bar, on a screen with room to spare. A page that grows later
        (or a short screen) still scrolls.
        """
        viewport = self._stack_scroll.viewport()
        width = viewport.width()
        need = max(
            page.heightForWidth(width) if page.hasHeightForWidth() else page.sizeHint().height()
            for page in [*self._pages, self.success_page]
        )
        deficit = need - viewport.height()
        if deficit <= 0:
            return
        height = self.height() + deficit
        screen = self.screen()
        top = None
        if screen is not None:
            # Leave room for the title bar and the panels around the work area.
            area = screen.availableGeometry()
            height = min(height, int(area.height() * 0.9))
            top = area.top()
        grow = height - self.height()
        if grow <= 0:
            return
        # Qt centred the dialog before this show event: keep it centred.
        y = self.y() - grow // 2
        # ``move`` takes the frame position, as ``y()`` reports it.
        self.move(self.x(), y if top is None else max(top, y))
        self.resize(self.width(), height)

    def closeEvent(self, event) -> None:
        self._save_draft()
        if self.applied:
            mark_completed(self._settings)
        self._settings.sync()
        unregister_language_callback(self._retranslate)
        super().closeEvent(event)
