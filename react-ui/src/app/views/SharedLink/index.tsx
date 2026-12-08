import React from "react";
import { useTranslation } from "react-i18next";
import { Module, ModuleBody } from "@wfp/react";
import MainLayout from "../../components/Layout";
import SharedLinkLandingPage from "../../components/SharedLinkLandingPage";

function SharedLink() {
  const { t } = useTranslation();
  return (
    <MainLayout
      title="Shared Survey"
      subTitle="Copy a survey from a shared link or export to the desired format"
      feedback={{ page: t("feedback.pages.sharedSurvey") }}
    >
      <Module>
        <ModuleBody className="shared-link-wrapper">
          <SharedLinkLandingPage />
        </ModuleBody>
      </Module>
    </MainLayout>
  );
}

export default SharedLink;
