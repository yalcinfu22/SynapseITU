Feature: Filtered eligibility search
  # Requirements Specification FR-35 and FR-36, Appendix A US-32.
  Scenario: US-32 A student sees only eligible opportunities at the selected institution
    Given a student profile and opportunities with must-have requirements
    When the student searches at "ITU" with eligible only enabled
    Then only "Medical image segmentation assistant" is listed as eligible
