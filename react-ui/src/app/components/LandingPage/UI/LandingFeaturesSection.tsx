import { FontAwesomeIcon } from "@fortawesome/react-fontawesome";
import {
  faChevronLeft,
  faChevronRight,
} from "@fortawesome/free-solid-svg-icons";
import React, { useEffect, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";
import { LANDING_FEATURES } from "./featuresData";
import { LandingFeatureCard } from "./LandingFeatureCard";
import styles from "../styles.module.scss";

export function LandingFeaturesSection() {
  const { t } = useTranslation();
  const [activeFeatureIndex, setActiveFeatureIndex] = useState(0);
  const [reducedMotion, setReducedMotion] = useState(
    () =>
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false,
  );
  const [visible, setVisible] = useState(() => !document.hidden);
  const [resumeAt, setResumeAt] = useState(0);
  const activeFeature = LANDING_FEATURES[activeFeatureIndex];
  const nextFeatureIndex = (activeFeatureIndex + 1) % LANDING_FEATURES.length;
  const activeScreenshotSrc = `${window.static_url || ""}img/${activeFeature.image}`;

  useEffect(() => {
    const handleVisibility = () => setVisible(!document.hidden);
    const motion = window.matchMedia?.("(prefers-reduced-motion: reduce)");
    const handleMotion = () => {
      setReducedMotion(motion?.matches ?? false);
    };
    document.addEventListener("visibilitychange", handleVisibility);
    motion?.addEventListener("change", handleMotion);
    return () => {
      document.removeEventListener("visibilitychange", handleVisibility);
      motion?.removeEventListener("change", handleMotion);
    };
  }, []);

  useEffect(() => {
    if (reducedMotion || !visible) return;
    const timeout = window.setTimeout(
      () => {
        if (!document.hidden) {
          setActiveFeatureIndex(
            (index) => (index + 1) % LANDING_FEATURES.length,
          );
        }
      },
      Math.max(1000, resumeAt - Date.now()),
    );
    return () => window.clearTimeout(timeout);
  }, [activeFeatureIndex, reducedMotion, resumeAt, visible]);

  const selectFeature = (index: number) => {
    setResumeAt(Date.now() + 2000);
    setActiveFeatureIndex(index);
  };

  const nextFeature = () => selectFeature(nextFeatureIndex);

  const previousFeature = () => {
    selectFeature(
      (activeFeatureIndex - 1 + LANDING_FEATURES.length) %
        LANDING_FEATURES.length,
    );
  };

  const featureImageAlt = useMemo(
    () =>
      t("landingPage.featureScreenshot", {
        feature: t(activeFeature.titleKey),
      }),
    [activeFeature.titleKey, t],
  );

  return (
    <div className={styles.mainContent}>
      <section
        id="about"
        className={styles.section}
        aria-labelledby="landing-features-title"
        aria-roledescription="carousel"
      >
        <div className={styles.sectionInner}>
          <div className={styles.sectionText}>
            <h2 id="landing-features-title" className={styles.sectionTitle}>
              {t("landingPage.featuresTitle")}
            </h2>
            <p className={styles.sectionIntro}>
              {t("landingPage.featuresIntro")}
            </p>
            <div
              className={styles.featuresGrid}
              role="group"
              aria-label={t("landingPage.featuresTitle")}
            >
              {LANDING_FEATURES.map((feature, index) => (
                <LandingFeatureCard
                  key={feature.titleKey}
                  id={`landing-feature-${index}`}
                  feature={feature}
                  isActive={index === activeFeatureIndex}
                  onSelect={() => selectFeature(index)}
                />
              ))}
            </div>
          </div>
          <div
            className={styles.sectionVisual}
            aria-live={reducedMotion ? "polite" : "off"}
            aria-atomic="true"
          >
            <button
              type="button"
              className={styles.screenshotWrapper}
              onClick={nextFeature}
              aria-label={`${t("actions.next")}: ${t(
                LANDING_FEATURES[nextFeatureIndex].titleKey,
              )}`}
            >
              <img
                className={styles.screenshot}
                alt={featureImageAlt}
                src={activeScreenshotSrc}
              />
              <div className={styles.screenshotCaption}>
                <h3 className={styles.screenshotTitle}>
                  {t(activeFeature.titleKey)}
                </h3>
                <p className={styles.screenshotText}>
                  {t(activeFeature.textKey)}
                </p>
              </div>
            </button>
            <div className={styles.carouselControls}>
              <button
                type="button"
                className={styles.carouselButton}
                onClick={previousFeature}
                aria-label={t("actions.previous")}
              >
                <FontAwesomeIcon icon={faChevronLeft} />
              </button>
              <div className={styles.carouselDots} aria-hidden="true">
                {LANDING_FEATURES.map((feature, index) => (
                  <span
                    key={feature.titleKey}
                    className={`${styles.carouselDot} ${
                      index === activeFeatureIndex
                        ? styles.carouselDotActive
                        : ""
                    }`}
                  />
                ))}
              </div>
              <button
                type="button"
                className={styles.carouselButton}
                onClick={nextFeature}
                aria-label={t("actions.next")}
              >
                <FontAwesomeIcon icon={faChevronRight} />
              </button>
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
