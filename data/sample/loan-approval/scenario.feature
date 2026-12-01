Feature: Loan approval

Scenario: Eligible applicant is approved
  Given an eligible applicant
  When the applicant submits a loan application
  And the eligibility check is completed
  Then the loan is approved
