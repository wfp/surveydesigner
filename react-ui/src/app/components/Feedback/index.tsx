import React, { useState } from "react";
import { useTranslation } from "react-i18next";
import { Button } from "@wfp/react";
import { FontAwesomeIcon } from "@fortawesome/react-fontawesome";
import { faCheck } from "@fortawesome/free-solid-svg-icons";
import { faThumbsDown, faThumbsUp } from "@fortawesome/free-regular-svg-icons";
import FeedbackModal from "./FeedbackModal";
import { FeedbackLocation, FeedbackSentiment } from "./Feedback.interface";

function Feedback({ pageKey = "general", ...location }: FeedbackLocation) {
  const { t } = useTranslation();
  const [sentiment, setSentiment] = useState<FeedbackSentiment | null>(null);
  const [thanked, setThanked] = useState(false);

  const closeModal = (sent: boolean) => {
    setSentiment(null);
    setThanked(sent);
  };

  return (
    <>
      <div className="feedback-thumbs">
        {thanked ? (
          <p className="feedback-thumbs__thanks" role="status">
            <FontAwesomeIcon icon={faCheck} aria-hidden="true" />
            {t("feedback.entry.thanks")}
          </p>
        ) : (
          <>
            <p className="feedback-thumbs__question">
              {t("feedback.entry.thumbsQuestion")}
            </p>
            <div className="feedback-thumbs__buttons">
              <Button
                kind="secondary"
                type="button"
                aria-pressed={sentiment === "POSITIVE"}
                className={`feedback-thumb${
                  sentiment === "POSITIVE" ? " feedback-thumb--pressed" : ""
                }`}
                onClick={() => setSentiment("POSITIVE")}
              >
                <FontAwesomeIcon icon={faThumbsUp} aria-hidden="true" />
                {t("feedback.entry.yes")}
              </Button>
              <Button
                kind="secondary"
                type="button"
                aria-pressed={sentiment === "NEGATIVE"}
                className={`feedback-thumb${
                  sentiment === "NEGATIVE" ? " feedback-thumb--pressed" : ""
                }`}
                onClick={() => setSentiment("NEGATIVE")}
              >
                <FontAwesomeIcon icon={faThumbsDown} aria-hidden="true" />
                {t("feedback.entry.no")}
              </Button>
            </div>
          </>
        )}
      </div>
      <FeedbackModal
        sentiment={sentiment}
        location={{ ...location, pageKey }}
        onClose={closeModal}
      />
    </>
  );
}

export default Feedback;
