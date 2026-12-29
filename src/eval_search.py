# Measure metric search on its own: is every correct tag among the k results? No API calls, so it costs nothing.
# "new" = the 20 questions below, written before any vector result was seen; users' words often differ from SEC's.
# "old" = the metric cases in evaluate.py (m01-m10), written for the full eval.
# How to combine the two searches was chosen on these same questions, so a final number needs fresh ones.
# Usage: python src/eval_search.py          (needs the model, see vectors.py)
import metrics
import vectors

CASES = [   # (question, every tag that means this metric)
    ("How much did Stryker spend buying back its own shares?", ["PaymentsForRepurchaseOfCommonStock"]),
    ("What are Medtronic's intangible assets worth, not counting goodwill?", ["IntangibleAssetsNetExcludingGoodwill"]),
    ("Which company spent the most on acquisitions?",
     ["PaymentsToAcquireBusinessesNetOfCashAcquired", "PaymentsToAcquireBusinessesGross"]),
    ("What was Dexcom's stock-based compensation expense?", ["ShareBasedCompensation"]),
    ("How much bad debt expense did Masimo record?", ["ProvisionForDoubtfulAccounts"]),
    ("What was ResMed's operating cash flow?",
     ["NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"]),
    ("How much cash did Boston Scientific pay in taxes?", ["IncomeTaxesPaidNet"]),
    ("How much does Baxter owe its employees in wages and bonuses?",
     ["EmployeeRelatedLiabilitiesCurrent", "AccruedSalariesWagesAndBenefitsCurrent"]),
    ("What was Stryker's cost of sales?", ["CostOfGoodsAndServicesSold", "CostOfRevenue"]),
    ("Which company had the highest pre-tax income?",
     ["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
      "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"]),
    ("What is Medtronic's total shareholder equity?",
     ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"]),
    ("What was Becton's depreciation and amortization expense?",
     ["DepreciationDepletionAndAmortization", "DepreciationAndAmortization"]),
    ("What are Dexcom's long-term operating lease liabilities?", ["OperatingLeaseLiabilityNoncurrent"]),
    ("How much interest did ResMed earn on its investments?", ["InvestmentIncomeInterest"]),
    ("How large are Baxter's pension obligations?",
     ["PensionAndOtherPostretirementDefinedBenefitPlansLiabilitiesNoncurrent"]),
    ("How much did layoffs and restructuring cost?", ["RestructuringCharges", "RestructuringCosts"]),
    ("Did any company write down its goodwill?", ["GoodwillImpairmentLoss", "GoodwillAndIntangibleAssetImpairment"]),
    ("How much money do customers owe West?",
     ["AccountsReceivableNetCurrent", "AccountsNotesAndLoansReceivableNetCurrent"]),
    ("What was Stryker's profit per share after dilution?", ["EarningsPerShareDiluted"]),
    ("How much long-term debt did Becton pay off?", ["RepaymentsOfLongTermDebt"]),
]


def main():
    from evaluate import CASES as FULL
    sets = {"new": CASES, "old": [(c["question"], c["tags"]) for c in FULL if "tags" in c]}
    known = {row["tag"] for row in metrics.load_index()}
    typos = [t for cases in sets.values() for _, tags in cases for t in tags if t not in known]
    assert not typos, f"not in the index: {typos}"
    methods = {"keyword": metrics.search, "vector": vectors.search, "hybrid": vectors.hybrid}
    for k in (15, 30):
        print(f"\ncorrect tags found in the top {k}")
        for name, search in methods.items():
            line, missed = f"  {name:8}", []
            for label, cases in sets.items():
                results = [(tag, tag in {row["tag"] for row in search(question, k)})
                           for question, tags in cases for tag in tags]
                line += f" {label} {sum(ok for _, ok in results)}/{len(results)}"
                missed += [tag for tag, ok in results if not ok]
            print(line)
            if name == "hybrid":
                print("           still missed:", ", ".join(missed) or "none")


if __name__ == "__main__":
    main()
