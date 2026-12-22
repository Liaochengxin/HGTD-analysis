#include "SQCAnalysis.h"
#include <TCanvas.h>
#include <TColor.h>
#include <TFile.h>
#include <TText.h>
#include <TH2.h>
#include <TSystem.h>
#include <TMultiGraph.h>
#include <fstream>

// sensorPrefix ends in the sensor serial, without the -<pad>.csv suffix.
void analyze_sqc(TString sensorPrefix, double temperature, TString output) {
    auto result = sqc::analyze(sensorPrefix + "-%d.csv", temperature);
    if (!output.EndsWith("/")) output += "/";
    gSystem->mkdir(output, true);
    const TString serial = gSystem->BaseName(sensorPrefix);
    TFile file(output + serial + ".root", "CREATE");
    if (file.IsZombie()) throw std::runtime_error("Cannot create SQC ROOT file");
    sqc::writeTree(result);
    TH2D vmap("VbdMap", serial + ";Column;Row;V_{bd} at 20 C [V]", 15, .5, 15.5, 15, .5, 15.5);
    TH2D imap("LeakageMap", serial + ";Column;Row;Leakage current [A]", 15, .5, 15.5, 15, .5, 15.5);
    auto* curves = file.mkdir("IV_Curves");
    if (!curves) throw std::runtime_error("Cannot create IV_Curves");
    curves->cd();
    TMultiGraph all;
    TCanvas canvas("sqc", "SQC", 900, 700);
    canvas.SetRightMargin(.17);
    canvas.SetLogy();
    for (int pad = 1; pad <= sqc::pads; ++pad) {
        const int col = (pad-1) % 15 + 1, row = 15 - (pad-1) / 15;
        vmap.SetBinContent(col, row, result.vbd[pad]);
        imap.SetBinContent(col, row, result.leakage[pad]);
        auto& graph = result.curves[pad];
        graph.SetTitle(serial + ";|Bias| [V];|Current| [A]");
        graph.SetLineColor(col + 1);
        graph.Write();
        all.Add(new TGraph(graph), "L");
    }
    all.SetTitle(serial + ";|Bias| [V];|Current| [A]");
    all.Draw("A");
    canvas.SaveAs(output + "IV_Full.png");
    canvas.SetLogy(false);
    file.cd();
    canvas.SetCanvasSize(1650, 1450);
    canvas.SetLeftMargin(.075);
    canvas.SetBottomMargin(.075);
    // Keep the low end bright enough for black labels.
    double stops[] = {0., .5, 1.};
    double red[]   = {.38, .35, 1.};
    double green[] = {.62, .82, .93};
    double blue[]  = {.98, .75, .28};
    TColor::CreateGradientColorTable(3, stops, red, green, blue, 64);
    TText text;
    text.SetTextAlign(22);
    text.SetTextFont(63);
    text.SetTextColor(kBlack);
    text.SetTextSize(22);
    for (auto* map : {&vmap, &imap}) {
        map->SetStats(false);
        for (auto* axis : {map->GetXaxis(), map->GetYaxis()}) {
            for (int bin = 1; bin <= 15; ++bin) axis->SetBinLabel(bin, Form("%d", bin));
            axis->SetTickLength(0);
        }
        map->GetZaxis()->SetTitleOffset(1.65);
        for (auto* axis : {map->GetXaxis(), map->GetYaxis(), map->GetZaxis()}) {
            axis->SetLabelFont(62);
            axis->SetTitleFont(62);
            axis->SetLabelSize(.02);
            axis->SetTitleSize(.022);
        }
        map->Write();  // Keep the ROOT leakage map in A, like the per-pad tree.
        if (map == &imap) {
            map->Scale(1e9);
            map->GetZaxis()->SetTitle("Leakage current [nA]");
        }
        map->SetTitle("#bf{" + serial + "}");
        map->Draw("COLZ");
        for (int pad = 1; pad <= sqc::pads; ++pad) {
            const int col = (pad-1) % 15 + 1, row = 15 - (pad-1) / 15;
            const double value = map->GetBinContent(col, row);
            const bool missing = map == &vmap && value == sqc::noCrossing;
            text.DrawText(col, row, missing ? "N/C" : Form("%.0f", value));
        }
        canvas.SaveAs(output + map->GetName() + ".png");
    }
    std::ofstream csv(output + "sensor_summary.csv");
    csv.exceptions(std::ios::failbit | std::ios::badbit);
    csv << sqc::summaryHeader;
    sqc::writeSummary(csv, result);
    csv.close();
}
