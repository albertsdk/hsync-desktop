# SPDX-License-Identifier: BSD-3-Clause
# Copyright (c) 2025 Alberto Basso

"""Step-by-step create/join wizards for temporary sharing.

The wizard only owns presentation and validation; the main window owns paths,
the engine and lifecycle. It replaces the former single create/join dialogs so
the user sees one decision at a time and the same visual language as the Setup
wizard: direction cards, Settings toggle switches.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import cast

from hsync_common.format import format_bytes
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from hsync_desktop.engine.async_probe import AsyncProbe, ProbeOutcome
from hsync_desktop.engine.endpoints import normalize_rendezvous_server_endpoints
from hsync_desktop.i18n import tr
from hsync_desktop.icons import icon, themed_icon
from hsync_desktop.temporary_share.dialog import (
    FolderSelectionControls,
    SafetyCodeDialog,
    generate_passphrase,
    generate_safety_code,
)
from hsync_desktop.temporary_share.invite import InviteError, decode_invite
from hsync_desktop.temporary_share.model import SelectionMode, ShareDirection, TemporarySharePlan
from hsync_desktop.temporary_share.session import has_user_content, suggested_receive_folder
from hsync_desktop.widgets.rendezvous_suggestions import RendezvousSuggestions
from hsync_desktop.widgets.toggle_switch import ToggleSwitch
from hsync_desktop.wizard.stepper import StepIndicator
from hsync_desktop.wizard.widgets import PrimaryButton, RadioCard, section_title

__all__ = ["CreateTemporaryShareWizard", "JoinTemporaryShareWizard"]

_Selection = tuple[str, Path | None, tuple[Path, ...], str | None]

_DIRECTIONS = (
    ("upload-only", "temporary.direction.send_only", "sync-upload"),
    ("download-only", "temporary.direction.receive_only", "sync-download"),
    ("bidirectional", "temporary.direction.exchange", "sync-bidirectional"),
)


# The stepper clips a step label when its cell falls below the label width:
# "Raggiungibilità"/"Erreichbarkeit" needs ~100 px, which the five equal cells
# only provide from this width up.
_MIN_WIDTH = 760
_MIN_HEIGHT = 520

# The reach card values ("lan" | "configured" | "another").
REACH_LAN = "lan"
REACH_CONFIGURED = "configured"
REACH_ANOTHER = "another"
# The create wizard's reach step (direction, content, options, reach, review).
_REACH_PAGE = 3


def _direction_label_key(direction: str) -> str:
    return {
        "upload-only": "temporary.direction.send_only",
        "download-only": "temporary.direction.receive_only",
        "bidirectional": "temporary.direction.exchange",
    }[direction]


def _target_label_key(direction: str) -> str:
    """Label of the single folder target a receiving direction uses."""
    return {
        "upload-only": "temporary.select.share_folder",
        "download-only": "temporary.select.receive_folder",
        "bidirectional": "temporary.select.exchange_folder",
    }[direction]


def default_target_folder(
    direction: str, initial_folder: Path | None, *, fresh: Path | None = None
) -> Path | None:
    """The folder a direction starts from.

    A receiving direction (``download-only`` and ``bidirectional``) opens on a
    folder this session creates, the same rule the participant flow follows: a
    temporary share never defaults to an existing folder, and the user still
    reaches one with Browse. Only a sending role (``upload-only``) starts from
    the folder it was opened with, which is the folder it shares in place.

    ``fresh`` lets the caller reuse the folder it already proposed, so flipping
    between cards never mints a new timestamp.
    """
    if direction == "upload-only":
        return initial_folder
    return fresh or suggested_receive_folder()


def _toggle_row(label: str, toggle: ToggleSwitch, description: str = "") -> QWidget:
    row = QWidget()
    layout = QHBoxLayout(row)
    layout.setContentsMargins(0, 0, 0, 0)
    text = QVBoxLayout()
    title = QLabel(label, row)
    title.setWordWrap(True)
    text.addWidget(title)
    if description:
        detail = QLabel(description, row)
        detail.setWordWrap(True)
        detail.setEnabled(False)
        text.addWidget(detail)
    layout.addLayout(text, 1)
    layout.addWidget(toggle)
    return row


def _nearest_existing(path: Path) -> Path:
    """*path* or its closest existing ancestor (a folder created at start)."""
    for candidate in (path, *path.parents):
        if candidate.exists():
            return candidate
    return path


def free_space_bytes(folder: Path | None) -> int | None:
    """Free bytes on the volume that will hold *folder*, or ``None`` if unknown."""
    try:
        return shutil.disk_usage(_nearest_existing(folder or Path.home())).free
    except OSError:
        return None


def insufficient_space_message(required: int, free: int) -> str:
    """Localized "not enough space" line shared by the wizard and the start gate."""
    return (
        tr("temporary.join.insufficient_space")
        .replace("{required}", format_bytes(required))
        .replace("{free}", format_bytes(free))
    )


def insufficient_space(folder: Path | None, required: int | None) -> bool:
    """Whether the destination cannot hold the bytes the invite offers."""
    if not required or required <= 0:
        return False
    free = free_space_bytes(folder)
    return free is not None and free < required


def _warning_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("inlineWarning")
    label.setWordWrap(True)
    label.hide()
    return label


def _saved_share_warning() -> QLabel:
    return _warning_label(tr("temporary.select.saved_share_warning"))


def _apply_saved_share_warning(
    label: QLabel,
    selection: _Selection,
    probe: Callable[[Path], bool] | None,
) -> None:
    """Show the warning only for a folder mode whose folder overlaps a saved root."""
    mode, folder, _sources, _problem = selection
    overlaps = mode == "folder" and folder is not None and probe is not None and probe(folder)
    label.setVisible(overlaps)


class _TemporaryWizard(QDialog):
    """Shared navigation shell; subclasses provide the pages."""

    def __init__(
        self,
        title: str,
        parent: QWidget | None = None,
        *,
        steps: int,
        step_keys: tuple[str, ...],
        back_to_setup: bool = False,
        persistent_folder_probe: Callable[[Path], bool] | None = None,
        preflight_start: Callable[[TemporarySharePlan], str | None] | None = None,
        confirm_start: Callable[[], bool] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        # Wider than the setup wizard: the stepper gives every step an equal
        # share, and the five-step create flow must show "Raggiungibilità"
        # whole even in the longer translations.
        self.setMinimumSize(_MIN_WIDTH, _MIN_HEIGHT)
        self._steps = steps
        self._index = 0
        self._plan: TemporarySharePlan | None = None
        self._back_to_setup = back_to_setup
        self._return_to_setup = False
        # A refused preflight or a declined confirmation keeps the review page
        # open instead of closing the wizard back to the main window.
        self._persistent_folder_probe = persistent_folder_probe
        self._preflight_start = preflight_start
        self._confirm_start = confirm_start

        root = QVBoxLayout(self)
        self._subtitle = QLabel(tr("wizard.subtitle"), self)
        self._subtitle.setWordWrap(True)
        self._subtitle.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        root.addWidget(self._subtitle)
        root.addSpacing(14)
        self._stepper = StepIndicator(steps, step_keys=step_keys)
        root.addWidget(self._stepper)
        root.addSpacing(14)
        self._page_title = section_title("")
        root.addWidget(self._page_title)
        self._stack = QStackedWidget(self)
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(self._stack)
        root.addWidget(scroll, 1)
        self._error = QLabel("", self)
        self._error.setObjectName("inlineError")
        self._error.setWordWrap(True)
        self._error.hide()
        root.addWidget(self._error)
        buttons = QHBoxLayout()
        self._back = QPushButton(tr("wizard.action.back"), self)
        self._back.setIcon(icon("go-previous"))
        self._back.clicked.connect(self._on_back)
        buttons.addWidget(self._back)
        buttons.addStretch(1)
        self._cancel = QPushButton(tr("btn.cancel"), self)
        self._cancel.clicked.connect(self.reject)
        buttons.addWidget(self._cancel)
        self._next = PrimaryButton(tr("wizard.action.continue"))
        self._next.setTrailingIcon(themed_icon("go-next", "#FFFFFF"))
        self._next.clicked.connect(self._on_next)
        buttons.addWidget(self._next)
        root.addLayout(buttons)

    def add_page(self, page: QWidget, title: str) -> None:
        page.setProperty("wizardTitle", title)
        self._stack.addWidget(page)

    def _show_page(self, index: int) -> None:
        self._index = max(0, min(index, self._steps - 1))
        self._stack.setCurrentIndex(self._index)
        self._stepper.set_current(self._index)
        current = self._stack.currentWidget()
        self._page_title.setText(str(current.property("wizardTitle") or "") if current else "")
        self._back.setVisible(self._index > 0 or self._back_to_setup)
        self._next.setTrailingIcon(themed_icon("go-next", "#FFFFFF"))
        self._next.setText(
            tr("temporary.create.action")
            if self._index == self._steps - 1 and isinstance(self, CreateTemporaryShareWizard)
            else (
                tr("temporary.join.action")
                if self._index == self._steps - 1
                else tr("wizard.action.continue")
            )
        )
        self._error.hide()
        self.on_page_shown(self._index)

    def on_page_shown(self, index: int) -> None:
        del index

    def validate_page(self, index: int) -> str | None:
        del index
        return None

    def build_plan(self) -> TemporarySharePlan | None:
        return None

    def _on_back(self) -> None:
        if self._index == 0 and self._back_to_setup:
            self._return_to_setup = True
            self.reject()
            return
        self._show_page(self._index - 1)

    def _on_next(self) -> None:
        problem = self.validate_page(self._index)
        if problem:
            self._show_error(problem)
            return
        if self._index < self._steps - 1:
            self._show_page(self._index + 1)
            return
        plan = self.build_plan()
        if plan is None:
            return
        problem = self._preflight_start(plan) if self._preflight_start else None
        if problem:
            self._show_error(problem)
            return
        # The code check comes before the stop confirmation: a wrong code must
        # never stop a running sync.
        if not self._verify_start_code(plan):
            return
        if self._confirm_start is not None and not self._confirm_start():
            return
        self._plan = plan
        self.accept()

    def _verify_start_code(self, plan: TemporarySharePlan) -> bool:
        """Hook for a flow that must confirm the invite before starting."""
        return True

    def _show_error(self, message: str) -> None:
        self._error.setText(message)
        self._error.show()

    def result_plan(self) -> TemporarySharePlan | None:
        return self._plan

    def return_to_setup(self) -> bool:
        """Whether Back on the first page asked to return to the setup wizard."""
        return self._return_to_setup


class CreateTemporaryShareWizard(_TemporaryWizard):
    """Direction → content → options → reach → review."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        initial_folder: Path | None = None,
        back_to_setup: bool = False,
        persistent_folder_probe: Callable[[Path], bool] | None = None,
        preflight_start: Callable[[TemporarySharePlan], str | None] | None = None,
        confirm_start: Callable[[], bool] | None = None,
        known_rendezvous: RendezvousSuggestions | None = None,
        probe_rendezvous: Callable[[str], ProbeOutcome] | None = None,
    ) -> None:
        super().__init__(
            tr("temporary.create.title"),
            parent,
            steps=5,
            step_keys=(
                "temporary.wizard.step.direction",
                "temporary.wizard.step.content",
                "temporary.wizard.step.protection",
                "temporary.wizard.step.reach",
                "temporary.wizard.step.review",
            ),
            back_to_setup=back_to_setup,
            persistent_folder_probe=persistent_folder_probe,
            preflight_start=preflight_start,
            confirm_start=confirm_start,
        )
        self._probe_rendezvous = probe_rendezvous
        # The typed list the last probe confirmed: Next re-probes only after an edit.
        self._reach_verified: str | None = None
        self._reach_probing: str | None = None
        self._reach_probe = AsyncProbe(self)
        self._reach_probe.done.connect(self._on_reach_probe_done)
        self._reach = REACH_LAN
        self._direction = "bidirectional"

        # 1 — direction cards
        direction_page = QWidget(self)
        direction_layout = QVBoxLayout(direction_page)
        self._direction_group = QButtonGroup(self)
        self._direction_cards: dict[str, RadioCard] = {}
        for direction, key, icon_name in _DIRECTIONS:
            card = RadioCard(
                direction,
                tr(key),
                tr(f"{key}.desc"),
                icon_name,
            )
            card.selected.connect(self._on_direction)
            self._direction_group.addButton(card.radio)
            self._direction_cards[direction] = card
            direction_layout.addWidget(card)
        self._direction_cards["bidirectional"].set_selected(True)
        direction_layout.addStretch(1)
        self.add_page(direction_page, tr("wizard.direction_title"))

        # 2 — content
        content_page = QWidget(self)
        content_layout = QVBoxLayout(content_page)
        self._content_hint = QLabel(content_page)
        self._content_hint.setWordWrap(True)
        content_layout.addWidget(self._content_hint)
        # A receiving direction opens on a folder this session creates: the
        # caller's folder is only the target of the sender card (shared in
        # place), so it is not the widget's start value.
        start_folder = default_target_folder("bidirectional", initial_folder)
        self._selection = FolderSelectionControls(
            content_page,
            allow_files=True,
            initial_folder=start_folder,
            default_folder=start_folder,
            folder_label=tr("temporary.select.share_folder"),
        )
        content_layout.addWidget(self._selection)
        self._content_warning = _saved_share_warning()
        content_layout.addWidget(self._content_warning)
        self._exchange_warning = _warning_label(tr("temporary.select.exchange_existing_warning"))
        content_layout.addWidget(self._exchange_warning)
        self._receive_warning = _warning_label(tr("temporary.summary.non_empty"))
        content_layout.addWidget(self._receive_warning)
        self._selection.selection_changed.connect(self._refresh_content_warning)
        content_layout.addStretch(1)
        self.add_page(content_page, tr("wizard.content_title"))

        # 3 — options
        options_page = QWidget(self)
        options_layout = QVBoxLayout(options_page)
        self._code = ToggleSwitch(options_page)
        self._code.setChecked(False)
        options_layout.addWidget(
            _toggle_row(
                tr("temporary.create.code"),
                self._code,
                tr("temporary.create.code_desc"),
            )
        )
        self._auto_end = ToggleSwitch(options_page)
        self._auto_end.setChecked(True)
        options_layout.addWidget(
            _toggle_row(
                tr("temporary.auto_end.title"),
                self._auto_end,
                tr("temporary.auto_end.desc"),
            )
        )
        options_layout.addStretch(1)
        self.add_page(options_page, tr("wizard.protection_title"))

        # 4 — reach
        reach_page = QWidget(self)
        reach_layout = QVBoxLayout(reach_page)
        self._reach_group = QButtonGroup(reach_page)
        self._reach_cards: dict[str, RadioCard] = {}
        lan_card = RadioCard(
            REACH_LAN, tr("temporary.reach.lan"), tr("temporary.reach.lan.desc"), "network-p2p"
        )
        self._reach_cards[REACH_LAN] = lan_card
        self._reach_group.addButton(lan_card.radio)
        lan_card.selected.connect(self._on_reach)
        reach_layout.addWidget(lan_card)
        self._reach_saved = QComboBox(reach_page)
        self._reach_saved.setAccessibleName(tr("temporary.reach.saved_label"))
        self._reach_saved.setVisible(False)
        # Hidden until a known server exists: the trusted ones arrive after the
        # client lists them, possibly while this step is already open.
        configured_card = RadioCard(
            REACH_CONFIGURED,
            tr("temporary.reach.configured"),
            tr("temporary.reach.configured.desc"),
            "network-cloud",
        )
        self._reach_cards[REACH_CONFIGURED] = configured_card
        self._reach_group.addButton(configured_card.radio)
        configured_card.selected.connect(self._on_reach)
        reach_layout.addWidget(configured_card)
        reach_layout.addWidget(self._reach_saved)
        self._known_rendezvous = known_rendezvous
        self._set_known_rendezvous(known_rendezvous.endpoints() if known_rendezvous else ())
        if known_rendezvous is not None:
            known_rendezvous.setParent(self)
            known_rendezvous.changed.connect(self._set_known_rendezvous)
        another_card = RadioCard(
            REACH_ANOTHER,
            tr("temporary.reach.another"),
            tr("temporary.reach.another.desc"),
            "network-cloud",
        )
        self._reach_cards[REACH_ANOTHER] = another_card
        self._reach_group.addButton(another_card.radio)
        another_card.selected.connect(self._on_reach)
        reach_layout.addWidget(another_card)
        self._reach_error = _warning_label(tr("temporary.reach.endpoints_invalid"))
        self._reach_endpoints = QLineEdit(reach_page)
        self._reach_endpoints.setPlaceholderText(tr("temporary.reach.endpoints_placeholder"))
        self._reach_endpoints.setVisible(False)
        self._reach_endpoints.setAccessibleName(tr("temporary.reach.endpoints_label"))
        self._reach_endpoints.textEdited.connect(self._reach_error.hide)
        reach_layout.addWidget(self._reach_endpoints)
        self._reach_status = QLabel(tr("common.checking"), reach_page)
        self._reach_status.hide()
        reach_layout.addWidget(self._reach_status)
        reach_layout.addWidget(self._reach_error)
        reach_layout.addStretch(1)
        lan_card.set_selected(True)
        self.add_page(reach_page, tr("wizard.reach_title"))

        # 5 — review
        review_page = QWidget(self)
        review_layout = QVBoxLayout(review_page)
        self._review = QLabel(review_page)
        self._review.setWordWrap(True)
        review_layout.addWidget(self._review)
        review_layout.addStretch(1)
        self.add_page(review_page, tr("wizard.review_title"))

        # The caller's folder is the sender card's target; a receiving direction
        # opens on a fresh folder and restores the caller's only on the way back.
        self._initial_folder = initial_folder
        self._fresh_folder: Path | None = start_folder
        self._on_direction("bidirectional")
        self._show_page(0)

    def _on_direction(self, direction: object) -> None:
        self._direction = str(direction)
        if not hasattr(self, "_selection"):
            return
        sender_only = self._direction == "upload-only"
        self._selection.set_allow_files(sender_only)
        # Only sending has two targets (a folder in place or selected files);
        # receive and exchange use the single implicit folder below.
        self._selection.set_mode_choice_visible(sender_only)
        self._apply_direction_folder()
        self._selection.set_folder_label(tr(_target_label_key(self._direction)))

    def _apply_direction_folder(self) -> None:
        """Apply the direction's target, keeping a folder the user picked.

        Only the generated folder is swapped in and out — minted once, so
        flipping between cards never changes its timestamp — while an explicit
        choice survives every reroute.
        """
        _mode, current, _sources, _problem = self._selection.selection()
        text = str(current) if current is not None else ""
        initial = self._initial_folder
        if self._direction != "upload-only":
            if text in ("", str(initial or "")):
                self._fresh_folder = default_target_folder(
                    self._direction, initial, fresh=self._fresh_folder
                )
                self._selection.set_folder(self._fresh_folder)
            return
        if (
            initial is not None
            and self._fresh_folder is not None
            and text == str(self._fresh_folder)
        ):
            self._selection.set_folder(initial)

    def _refresh_content_warning(self) -> None:
        selection = self._selection.selection()
        _apply_saved_share_warning(self._content_warning, selection, self._persistent_folder_probe)
        mode, folder, _sources, _problem = selection
        self._exchange_warning.setVisible(
            mode == "folder"
            and self._direction == "bidirectional"
            and has_user_content(folder) is True
        )
        self._receive_warning.setVisible(
            mode == "folder"
            and self._direction == "download-only"
            and has_user_content(folder) is True
        )

    def on_page_shown(self, index: int) -> None:
        if index == 1:
            # Only sending needs guidance: receive and exchange have a single,
            # labelled folder target whose purpose the label already states.
            if self._direction == "upload-only":
                self._content_hint.setText(tr("wizard.content_hint"))
                self._content_hint.show()
            else:
                self._content_hint.hide()
            self._refresh_content_warning()
        if index == 4:
            _mode, folder, _sources, _problem = self._selection.selection()
            parts = [
                tr("temporary.summary.direction").replace(
                    "{direction}", tr(_direction_label_key(self._direction))
                ),
                tr("temporary.summary.code_on")
                if self._code.isChecked()
                else tr("temporary.summary.code_off"),
                tr("temporary.summary.auto_end_on")
                if self._auto_end.isChecked()
                else tr("temporary.summary.auto_end_off"),
                self._reach_summary(),
            ]
            if folder is not None:
                parts.append(tr("temporary.summary.folder_path").replace("{path}", str(folder)))
            self._review.setText("\n\n".join(parts))

    def _set_known_rendezvous(self, endpoints: tuple[str, ...]) -> None:
        """Offer *endpoints* on the saved-server card, keeping the current pick."""
        current = self._reach_saved.currentText()
        self._reach_saved.clear()
        self._reach_saved.addItems(list(endpoints))
        if current in endpoints:
            self._reach_saved.setCurrentText(current)
        self._reach_cards[REACH_CONFIGURED].setVisible(bool(endpoints))

    def _on_reach(self, _value: object) -> None:
        self._reach = next(
            (key for key, card in self._reach_cards.items() if card.is_selected()),
            REACH_LAN,
        )
        self._reach_saved.setVisible(self._reach == REACH_CONFIGURED)
        self._reach_endpoints.setVisible(self._reach == REACH_ANOTHER)
        self._reach_error.hide()

    def _reach_endpoints_value(self) -> str | None:
        """Return the validated endpoint list for "another"; None when invalid."""
        raw = self._reach_endpoints.text().strip()
        if not raw:
            self._reach_error.setText(tr("temporary.reach.endpoints_required"))
            return None
        try:
            normalized = normalize_rendezvous_server_endpoints(raw)
        except ValueError:
            self._reach_error.setText(tr("temporary.reach.endpoints_invalid"))
            return None
        if not normalized:
            self._reach_error.setText(tr("temporary.reach.endpoints_required"))
            return None
        return normalized

    def _reach_endpoints_for_plan(self) -> tuple[str, ...]:
        if self._reach == REACH_CONFIGURED:
            chosen = self._reach_saved.currentText()
            return (chosen,) if chosen else ()
        if self._reach == REACH_ANOTHER:
            normalized = self._reach_endpoints_value()
            return tuple(normalized.split(",")) if normalized else ()
        return ()

    def _reach_summary(self) -> str:
        endpoints = self._reach_endpoints_for_plan()
        if not endpoints:
            return tr("temporary.summary.reach_lan")
        joined = ", ".join(endpoints)
        key = (
            "temporary.summary.reach_configured"
            if self._reach == REACH_CONFIGURED
            else "temporary.summary.reach_another"
        )
        return tr(key).replace("{endpoints}", joined)

    def _on_next(self) -> None:
        """Probe a typed discovery server before leaving the reach step.

        A server that does not answer would make every invite unusable, so the
        reach step only advances once the list answered; an unchanged list is
        not probed twice.
        """
        if (
            self._index == _REACH_PAGE
            and self._reach == REACH_ANOTHER
            and self._probe_rendezvous is not None
        ):
            normalized = self._reach_endpoints_value()
            if normalized is not None and normalized != self._reach_verified:
                self._start_reach_probe(normalized)
                return
        super()._on_next()

    def _start_reach_probe(self, normalized: str) -> None:
        probe = cast(Callable[[str], ProbeOutcome], self._probe_rendezvous)
        self._reach_probing = normalized
        self._set_reach_busy(True)
        self._reach_probe.start(lambda: probe(normalized))

    def _set_reach_busy(self, busy: bool) -> None:
        self._reach_error.hide()
        self._error.hide()
        self._reach_status.setVisible(busy)
        for widget in (self._next, self._back, self._reach_endpoints):
            widget.setEnabled(not busy)
        for card in self._reach_cards.values():
            card.setEnabled(not busy)

    def _on_reach_probe_done(self, outcome: object) -> None:
        self._set_reach_busy(False)
        if isinstance(outcome, ProbeOutcome) and outcome.ok:
            self._reach_verified = self._reach_probing
            super()._on_next()
            return
        self._reach_error.setText(tr("temporary.reach.endpoints_unreachable"))
        self._reach_error.show()

    def done(self, result: int) -> None:
        self._reach_probe.cancel()
        if self._known_rendezvous is not None:
            self._known_rendezvous.cancel()
        super().done(result)

    def validate_page(self, index: int) -> str | None:
        if index == 1:
            _mode, _folder, _sources, problem = self._selection.selection()
            return problem
        if index == _REACH_PAGE:
            if self._reach == REACH_ANOTHER and self._reach_endpoints_value() is None:
                # Keep the inline error as the specific message; the shared banner
                # carries the same reason so Next never advances on an invalid list.
                return tr("temporary.reach.endpoints_invalid")
            return None
        if index == 4:
            _mode, _folder, _sources, problem = self._selection.selection()
            return problem
        return None

    def build_plan(self) -> TemporarySharePlan | None:
        mode, folder, sources, _problem = self._selection.selection()
        return TemporarySharePlan(
            role="host",
            direction=cast(ShareDirection, self._direction),
            password=generate_passphrase(),
            code=generate_safety_code() if self._code.isChecked() else None,
            selection_mode=cast(SelectionMode, mode),
            source_paths=sources,
            receive_folder=folder,
            auto_end_after_sync=self._auto_end.isChecked(),
            endpoints=self._reach_endpoints_for_plan(),
        )


class JoinTemporaryShareWizard(_TemporaryWizard):
    """Invite → local content → review/options."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        initial_folder: Path | None = None,
        back_to_setup: bool = False,
        persistent_folder_probe: Callable[[Path], bool] | None = None,
        preflight_start: Callable[[TemporarySharePlan], str | None] | None = None,
        confirm_start: Callable[[], bool] | None = None,
    ) -> None:
        super().__init__(
            tr("temporary.join.title"),
            parent,
            steps=3,
            step_keys=(
                "temporary.wizard.step.invite",
                "temporary.wizard.step.content",
                "temporary.wizard.step.review",
            ),
            back_to_setup=back_to_setup,
            persistent_folder_probe=persistent_folder_probe,
            preflight_start=preflight_start,
            confirm_start=confirm_start,
        )
        self._invite_plan: TemporarySharePlan | None = None
        self._initial_folder = initial_folder
        self._selection_direction = ""

        invite_page = QWidget(self)
        invite_layout = QVBoxLayout(invite_page)
        intro = QLabel(tr("temporary.join.intro"), invite_page)
        intro.setWordWrap(True)
        invite_layout.addWidget(intro)
        self._invite_text = QPlainTextEdit(invite_page)
        self._invite_text.setPlaceholderText(tr("temporary.join.placeholder"))
        self._invite_text.setFixedHeight(110)
        self._invite_text.textChanged.connect(self._update_invite_preview)
        invite_layout.addWidget(self._invite_text)
        self._invite_preview = QLabel("", invite_page)
        self._invite_preview.setWordWrap(True)
        self._invite_preview.hide()
        invite_layout.addWidget(self._invite_preview)
        invite_layout.addStretch(1)
        self.add_page(invite_page, tr("wizard.invite_title"))

        content_page = QWidget(self)
        content_layout = QVBoxLayout(content_page)
        self._join_selection = FolderSelectionControls(
            content_page,
            allow_files=False,
            initial_folder=initial_folder,
            default_folder=suggested_receive_folder(),
            folder_label=tr("temporary.select.receive_folder"),
        )
        self._join_selection.setVisible(False)
        content_layout.addWidget(self._join_selection)
        self._join_warning = _saved_share_warning()
        content_layout.addWidget(self._join_warning)
        self._join_space_warning = _warning_label(tr("temporary.join.insufficient_space"))
        content_layout.addWidget(self._join_space_warning)
        self._join_exchange_warning = _warning_label(
            tr("temporary.select.exchange_existing_warning")
        )
        content_layout.addWidget(self._join_exchange_warning)
        self._join_receive_warning = _warning_label(tr("temporary.summary.non_empty"))
        content_layout.addWidget(self._join_receive_warning)
        self._join_selection.selection_changed.connect(self._refresh_join_warning)
        content_layout.addStretch(1)
        self.add_page(content_page, tr("wizard.join_content_title"))

        review_page = QWidget(self)
        review_layout = QVBoxLayout(review_page)
        self._join_review = QLabel(review_page)
        self._join_review.setWordWrap(True)
        review_layout.addWidget(self._join_review)
        review_layout.addStretch(1)
        self.add_page(review_page, tr("wizard.review_title"))
        self._show_page(0)

    def _decode(self) -> TemporarySharePlan | None:
        try:
            return decode_invite(self._invite_text.toPlainText())
        except InviteError:
            return None

    def _update_invite_preview(self) -> None:
        plan = self._decode()
        if plan is None:
            self._invite_preview.hide()
            return
        direction = tr(_direction_label_key(plan.participant_direction))
        text = tr("temporary.summary.direction").replace("{direction}", direction)
        if plan.endpoints:
            reach = tr("temporary.summary.reach_invite").replace(
                "{endpoints}", ", ".join(plan.endpoints)
            )
        else:
            reach = tr("temporary.summary.reach_lan")
        text = f"{text}\n\n{reach}"
        self._invite_preview.setText(text)
        self._invite_preview.show()

    def _configure_join_selection(self, participant_direction: str) -> None:
        if participant_direction != self._selection_direction:
            self._selection_direction = participant_direction
            self._join_selection.set_allow_files(participant_direction == "upload-only")
            # A sending participant picks a folder or files; receive and exchange
            # have the single implicit folder below.
            self._join_selection.set_mode_choice_visible(participant_direction == "upload-only")
            self._join_selection.set_folder_label(tr(_target_label_key(participant_direction)))
            # The participant never inherits the creator's folder choice: a
            # receiving direction opens on a fresh folder, and only a sender
            # keeps the folder it was opened with.
            target = default_target_folder(participant_direction, self._initial_folder)
            if target is not None:
                self._join_selection.set_folder(target)
        self._join_selection.setVisible(True)

    def _refresh_join_warning(self) -> None:
        selection = self._join_selection.selection()
        _apply_saved_share_warning(self._join_warning, selection, self._persistent_folder_probe)
        mode, folder, _sources, _problem = selection
        plan = self._decode()
        required = plan.required_bytes if plan is not None else None
        self._join_space_warning.setVisible(insufficient_space(folder, required))
        exchange = plan is not None and plan.participant_direction == "bidirectional"
        self._join_exchange_warning.setVisible(
            mode == "folder" and exchange and has_user_content(folder) is True
        )
        receiving = plan is not None and plan.participant_direction == "download-only"
        self._join_receive_warning.setVisible(
            mode == "folder" and receiving and has_user_content(folder) is True
        )

    def _verify_start_code(self, plan: TemporarySharePlan) -> bool:
        if not plan.code:
            return True
        dialog = SafetyCodeDialog(plan.code, cast(QWidget, self))
        return dialog.exec() == QDialog.DialogCode.Accepted

    def _review_space_problem(self, plan: TemporarySharePlan, folder: Path | None) -> bool:
        """Whether the invite's size does not fit the destination folder."""
        downloading = plan.participant_direction in ("download-only", "bidirectional")
        return downloading and insufficient_space(folder, plan.required_bytes)

    def on_page_shown(self, index: int) -> None:
        if index == 1:
            plan = self._decode()
            if plan is not None:
                self._configure_join_selection(plan.participant_direction)
                self._refresh_join_warning()
        if index == 2:
            plan = self._decode()
            if plan is None:
                self._join_review.setText("")
                return
            direction = tr(_direction_label_key(plan.participant_direction))
            _mode, folder, _sources, _problem = self._join_selection.selection()
            parts = [
                tr("temporary.summary.direction").replace("{direction}", direction),
                tr("temporary.summary.code_on") if plan.code else tr("temporary.summary.code_off"),
                tr("temporary.summary.reach_invite").replace(
                    "{endpoints}", ", ".join(plan.endpoints)
                )
                if plan.endpoints
                else tr("temporary.summary.reach_lan"),
            ]
            if folder is not None:
                parts.append(tr("temporary.summary.folder_path").replace("{path}", str(folder)))
            required = plan.required_bytes
            if required:
                parts.append(
                    tr("temporary.summary.space_needed").replace(
                        "{required}", format_bytes(required)
                    )
                )
            self._join_review.setText("\n\n".join(parts))

    def validate_page(self, index: int) -> str | None:
        if index == 0:
            plan = self._decode()
            if plan is None:
                return tr("temporary.join.error.generic")
            self._invite_plan = plan
        if index == 1:
            _mode, folder, _sources, problem = self._join_selection.selection()
            if problem:
                return problem
            plan = self._decode()
            if plan is not None and self._review_space_problem(plan, folder):
                return insufficient_space_message(
                    plan.required_bytes or 0, free_space_bytes(folder) or 0
                )
        return None

    def build_plan(self) -> TemporarySharePlan | None:
        if self._invite_plan is None:
            return None
        mode, folder, sources, _problem = self._join_selection.selection()
        return replace(
            self._invite_plan,
            selection_mode=cast(SelectionMode, mode),
            source_paths=sources,
            receive_folder=folder,
        )
