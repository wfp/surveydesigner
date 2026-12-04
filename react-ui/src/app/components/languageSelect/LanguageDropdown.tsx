import React, { useState, useRef, useEffect, useId } from "react";
import { useTranslation } from "react-i18next";
import { faChevronDown } from "@fortawesome/free-solid-svg-icons";
import { FontAwesomeIcon } from "@fortawesome/react-fontawesome";
import { Button } from "@wfp/react";
import { langFlags } from "./flags";
import { languages, onChangeLanguage, getUserLanguage } from "../../utils/i18n";

export function LanguageDropdown() {
  const { t, i18n } = useTranslation();
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);
  const ref = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const options = useRef<(HTMLButtonElement | null)[]>([]);
  const menuId = useId();
  const triggerId = useId();
  const languageCode = (
    i18n.resolvedLanguage ||
    i18n.language ||
    getUserLanguage()
  ).split("-")[0];
  const currentIndex = Math.max(
    0,
    languages.findIndex((language) => language.value === languageCode),
  );
  const current = languages[currentIndex];
  const CurrentFlag = langFlags[current.value];

  useEffect(() => {
    const handleClickOutside = (event: MouseEvent) => {
      if (ref.current && !ref.current.contains(event.target as Node))
        setOpen(false);
    };
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  useEffect(() => {
    if (open) options.current[activeIndex]?.focus();
  }, [open, activeIndex]);

  const openMenu = () => {
    setActiveIndex(currentIndex);
    setOpen(true);
  };

  return (
    <div
      ref={ref}
      style={{ position: "relative" }}
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null))
          setOpen(false);
      }}
      onKeyDown={(event) => {
        if (event.key === "Escape" && open) {
          event.preventDefault();
          setOpen(false);
          trigger.current?.focus();
        }
      }}
    >
      <Button
        ref={trigger}
        id={triggerId}
        kind="ghost"
        small
        icon={CurrentFlag ? React.createElement(CurrentFlag) : undefined}
        onClick={() => (open ? setOpen(false) : openMenu())}
        onKeyDown={(event) => {
          if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            event.preventDefault();
            openMenu();
          }
        }}
        aria-expanded={open}
        aria-controls={open ? menuId : undefined}
        aria-haspopup="listbox"
        aria-label={t("actions.selectLanguage")}
      >
        <span
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: "0.375rem",
          }}
        >
          {current.label}
          <FontAwesomeIcon
            icon={faChevronDown}
            aria-hidden="true"
            style={{
              fontSize: "0.75rem",
              transform: open ? "rotate(180deg)" : "rotate(0deg)",
              transition: "transform 160ms ease",
            }}
          />
        </span>
      </Button>
      {open && (
        <ul
          id={menuId}
          role="listbox"
          aria-labelledby={triggerId}
          onKeyDown={(event) => {
            if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
              event.preventDefault();
              setActiveIndex((index) =>
                event.key === "Home"
                  ? 0
                  : event.key === "End"
                    ? languages.length - 1
                    : (index +
                        (event.key === "ArrowDown" ? 1 : -1) +
                        languages.length) %
                      languages.length,
              );
            }
          }}
          style={{
            position: "absolute",
            top: "100%",
            right: 0,
            marginTop: "4px",
            minWidth: "160px",
            padding: "4px 0",
            listStyle: "none",
            background: "#fff",
            border: "1px solid rgba(0, 0, 0, 0.1)",
            borderRadius: "8px",
            boxShadow: "0 4px 12px rgba(0, 0, 0, 0.12)",
            zIndex: 1000,
          }}
        >
          {languages.map((language, index) => {
            const Flag = langFlags[language.value];
            return (
              <li key={language.value} role="presentation">
                <Button
                  ref={(element) => {
                    options.current[index] = element;
                  }}
                  kind="ghost"
                  small
                  role="option"
                  aria-selected={language.value === current.value}
                  tabIndex={index === activeIndex ? 0 : -1}
                  icon={Flag ? React.createElement(Flag) : undefined}
                  iconReverse
                  onClick={() => {
                    void onChangeLanguage(language);
                    setOpen(false);
                    trigger.current?.focus();
                  }}
                  style={{
                    justifyContent: "flex-start",
                    width: "100%",
                    padding: "0.5rem 1rem",
                    background:
                      language.value === current.value
                        ? "rgba(0, 82, 136, 0.08)"
                        : "transparent",
                  }}
                >
                  {language.label}
                </Button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
