import React, { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Button, Callout, Checkbox, Modal, TextArea } from "@wfp/react";
import { FontAwesomeIcon } from "@fortawesome/react-fontawesome";
import { faCheck } from "@fortawesome/free-solid-svg-icons";
import { isAxiosError } from "axios";
import { Cookies } from "react-cookie";
import { API } from "../../utils";
import {
  FEEDBACK_MESSAGE_MAX_LENGTH,
  FeedbackModalProps,
  FeedbackTopic,
} from "./Feedback.interface";

type SendStatus = "idle" | "sending" | "sent" | "error" | "topicsChanged";

const FOCUSABLE =
  'button:not([disabled]), textarea, input:not([disabled]), [href], [tabindex]:not([tabindex="-1"])';

// @wfp/react's Modal never applies selectorPrimaryFocus, ignores Escape and
// lets Tab leave the dialog, so the feedback dialog handles those itself.
function focusFirstField(node: HTMLElement | null) {
  (node?.querySelector("textarea") ?? node?.querySelector("button"))?.focus();
}

export function FeedbackModal({
  sentiment,
  location,
  onClose,
}: FeedbackModalProps) {
  const { t } = useTranslation();
  const open = sentiment !== null;
  const isCategories = sentiment === "NEGATIVE";
  const variant = isCategories ? "categories" : "simple";
  const [topics, setTopics] = useState<string[]>([]);
  const [options, setOptions] = useState<FeedbackTopic[]>([]);
  const [topicsUnavailable, setTopicsUnavailable] = useState(false);
  const [topicsRevision, setTopicsRevision] = useState(0);
  const [message, setMessage] = useState("");
  const [canContact, setCanContact] = useState(false);
  const [status, setStatus] = useState<SendStatus>("idle");

  useEffect(() => {
    if (open) {
      setTopics([]);
      setMessage("");
      setCanContact(false);
      setStatus("idle");
    }
  }, [open]);

  const isSent = status === "sent";
  useEffect(() => {
    if (!isCategories) return;
    const controller = new AbortController();
    setOptions([]);
    setTopics([]);
    setTopicsUnavailable(false);
    API.get<FeedbackTopic[]>("feedback/topics/", {
      params: { page_key: location.pageKey },
      signal: controller.signal,
    })
      .then(({ data }) => {
        if (!controller.signal.aborted) setOptions(data);
      })
      .catch(() => {
        if (!controller.signal.aborted) setTopicsUnavailable(true);
      });
    return () => controller.abort();
  }, [isCategories, location.pageKey, topicsRevision]);

  const canSend = message.trim().length > 0 && status !== "sending";

  const toggleTopic = (topic: string) =>
    setTopics((picked) =>
      picked.includes(topic)
        ? picked.filter((value) => value !== topic)
        : [...picked, topic],
    );

  const close = () => onClose(isSent);
  const closeRef = useRef(close);
  closeRef.current = close;

  useEffect(() => {
    if (!open) return undefined;
    const opener =
      document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;
    const onKeyDown = (event: KeyboardEvent) => {
      const dialog = document.querySelector<HTMLElement>(
        ".feedback-modal .wfp--modal-container",
      );
      if (!dialog) return;
      if (event.key === "Escape") {
        event.preventDefault();
        closeRef.current();
        return;
      }
      if (event.key !== "Tab") return;
      const focusables = Array.from(
        dialog.querySelectorAll<HTMLElement>(FOCUSABLE),
      );
      if (focusables.length === 0) return;
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      const active = document.activeElement;
      const outside = !dialog.contains(active);
      if (event.shiftKey && (active === first || outside)) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && (active === last || outside)) {
        event.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      if (opener?.isConnected) opener.focus();
    };
  }, [open]);

  const send = async () => {
    if (!canSend || !sentiment) return;
    setStatus("sending");
    const csrfToken = new Cookies().get("csrftoken");
    try {
      await API.post(
        "feedback/",
        {
          message: message.trim(),
          topics: isCategories ? topics : [],
          sentiment,
          context: {
            page: location.page,
            page_key: location.pageKey,
            survey_name: location.surveyName,
            survey_uuid: location.surveyUuid,
            page_url: window.location.href,
          },
          can_contact: canContact,
        },
        {
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": csrfToken,
          },
        },
      );
      setStatus("sent");
    } catch (error) {
      if (isAxiosError(error) && error.response?.data?.topics) {
        setStatus("topicsChanged");
        setTopicsRevision((revision) => revision + 1);
      } else {
        setStatus("error");
      }
    }
  };

  const contextSummary = [
    location.page,
    location.surveyName,
    t("feedback.form.contextBrowser"),
  ]
    .filter(Boolean)
    .join(" · ");

  const sentContent = (
    <div className="feedback-modal__sent" ref={focusFirstField}>
      <span className="feedback-modal__sent-icon" aria-hidden="true">
        <FontAwesomeIcon icon={faCheck} />
      </span>
      <h2>{t("feedback.sent.title")}</h2>
      <p>{t("feedback.sent.body")}</p>
      <Button kind="primary" onClick={close}>
        {t("feedback.sent.back")}
      </Button>
    </div>
  );

  const title = isSent
    ? t("feedback.sent.title")
    : t(`feedback.form.${variant}.title`);

  return (
    <Modal
      open={open}
      lazyLoad
      passiveModal={isSent}
      className={`feedback-modal${isSent ? " feedback-modal--sent" : ""}`}
      modalAriaLabel={title}
      modalHeading={isSent ? undefined : title}
      onRequestClose={close}
      onRequestSubmit={send}
      onSecondarySubmit={close}
      secondaryButtonText={t("actions.cancel")}
      primaryButtonText={
        status === "sending"
          ? t("feedback.form.sending")
          : t("feedback.form.send")
      }
      primaryButtonDisabled={!canSend}
      iconDescription={t("actions.close")}
    >
      {isSent ? (
        sentContent
      ) : (
        <div ref={focusFirstField}>
          <p className="feedback-modal__subtitle">
            {t(`feedback.form.${variant}.subtitle`)}
          </p>
          <div className="feedback-modal__body">
            {isCategories && options.length > 0 && (
              <fieldset className="feedback-topics">
                <legend className="feedback-topics__legend">
                  {t("feedback.form.topic")}{" "}
                  <span className="feedback-muted">
                    {t("feedback.form.optional")}
                  </span>
                </legend>
                <div className="feedback-topics__list">
                  {options.map(({ code, label }) => {
                    const selected = topics.includes(code);
                    return (
                      <Button
                        key={code}
                        kind="secondary"
                        small
                        type="button"
                        aria-pressed={selected}
                        className={`feedback-chip${
                          selected ? " feedback-chip--selected" : ""
                        }`}
                        onClick={() => toggleTopic(code)}
                      >
                        {selected && (
                          <FontAwesomeIcon
                            icon={faCheck}
                            className="feedback-chip__check"
                            aria-hidden="true"
                          />
                        )}
                        {label}
                      </Button>
                    );
                  })}
                </div>
              </fieldset>
            )}

            {isCategories && topicsUnavailable && (
              <p role="status">{t("feedback.form.topicsUnavailable")}</p>
            )}
            {status === "topicsChanged" && (
              <p role="status">{t("feedback.form.topicsChanged")}</p>
            )}

            <div className="feedback-message">
              {/* TextArea's own label has no htmlFor, so label it here. */}
              <label htmlFor="feedback-message" className="wfp--label">
                {t("feedback.form.message")}
              </label>
              <TextArea
                id="feedback-message"
                name="message"
                hideLabel
                placeholder={t("feedback.form.messagePlaceholder")}
                rows={5}
                maxLength={FEEDBACK_MESSAGE_MAX_LENGTH}
                value={message}
                onChange={(event: React.ChangeEvent<HTMLTextAreaElement>) =>
                  setMessage(event.target.value)
                }
              />
              <div className="feedback-message__count" aria-live="polite">
                {t("feedback.form.count", {
                  count: message.length,
                  max: FEEDBACK_MESSAGE_MAX_LENGTH,
                })}
              </div>
            </div>

            <div className="feedback-context">
              <strong>{t("feedback.form.contextIncluded")}</strong>
              <p className="feedback-context__summary">{contextSummary}</p>
            </div>

            <Checkbox
              id="feedback-can-contact"
              labelText={t("feedback.form.contact")}
              checked={canContact}
              onChange={(event: React.ChangeEvent<HTMLInputElement>) =>
                setCanContact(event.target.checked)
              }
              wrapperClassName="feedback-checkbox"
            />

            {status === "error" && (
              <Callout kind="error" title={t("feedback.form.error")} />
            )}
          </div>
        </div>
      )}
    </Modal>
  );
}

export default FeedbackModal;
