// 15×1 探针卡 vs 探针台 数据交叉校验
// 统一流程：先找全局最小 Vbd，再统一偏压测漏电流
// 文件中保存的vbdmin进行了温度校正
// Tianyuan Zhang, IHEP  tyzhang@ihep.ac.cn

#include "../SQC/SQCAnalysis.h"
#include <TH2.h>
#include <TColor.h>
#include <TLine.h>
#include <TMath.h>
#include <TLatex.h>
#include <TLegend.h>
#include <TGraph.h>
#include <TStyle.h>
#include <TCanvas.h>
#include <TFile.h>
#include <TGaxis.h>
#include <TSystem.h>
#include <TText.h>
#include <TROOT.h>
#include <TTree.h>

#include <fstream>
#include <iostream>
#include <iomanip>
#include <cmath>   // 新增：支持 std::abs()

#define Sup 300        // 直方图电压上限
#define VBD 165        // 合格阈值电压

#define WAFER REPLACE_WAFERNUM
#define SENSOR REPLACE_SENSORNUM

// Solid black cell borders, matching the standalone SQC maps. The map
// histograms are 31 bins wide: ProbeCard bins 1-15 (x 0-15), empty gap bin
// 16, Needle bins 17-31 (x 16-31); both panels span y 0-15.
static void draw_pad_grid() {
    TLine line;
    line.SetLineColor(kBlack);
    line.SetLineWidth(2);
    for (int k = 0; k <= 15; ++k) {
        line.DrawLine(k, 0, k, 15);        // ProbeCard column borders
        line.DrawLine(16 + k, 0, 16 + k, 15);  // Needle column borders
        line.DrawLine(0, k, 15, k);        // row borders, ProbeCard side
        line.DrawLine(16, k, 31, k);       // row borders, Needle side
    }
}

void temp_vbdmin_cross_toIME_v2(double Tp = 20.0, double Tn = 20.0,
                                TString addIME = "/mnt/d/HGTD/2nd/20WS0013600003/20WS2036000302-%d.csv", //ProbeCard IME
                                TString addIHEP = "/mnt/d/HGTD/SQC_sample/CERN/2nd_batch/B36_3/20WS0013600003/20WS2036000302-%d.csv",       //Needle IHEP Huairou
                                TString out = "/mnt/d/HGTD/per_pad_2nd/B36/W3_P2/")
{
    gSystem->mkdir(out, kTRUE);

    // ---------- 0. 存储 ----------
    const int NProbe = 15;
    const int NNeedle = sqc::pads;

    double ProbeVbd[NProbe + 1] = { 0 };   // 1..15
    bool ProbeVbdValid[NProbe + 1] = { false };
    double ProbeLKG[NProbe + 1] = { 0 };
    auto needle = sqc::analyze(addIHEP, Tn);
    const auto& NeedleVbd = needle.vbd;
    const auto& NeedleLKG = needle.leakage;

    double ProbeVbdMin = 1e3;
    double ProbeVbdMin20d = 1e3;
    double ProbeVbdMax = 0;
    double ProbeLKGMin = 1;
    double ProbeLKGMax = 1e-11;
    int validProbe = 0;

    // Tp/Tn 由函数参数传入: Tp=探卡(CQC)测试温度, Tn=探针台(SQC)测试温度

    // ---------- 1. 第一轮：仅取 Vbd ----------
    // --- 探针卡 15 通道 ---
    for (int i = 1; i <= NProbe; ++i)
    {
        TGraph* g = new TGraph(Form(addIME, i), "%lg,%lg");
        int N = g->GetN();
        if (!N) { delete g; continue; }
        ProbeVbdValid[i] = true;
        double* vx = g->GetX(); double* vy = g->GetY();
        for (int k = 0; k < N; ++k) { vx[k] = vx[k]; vy[k] = vy[k]; }
        double Vbd = Sup;
        double Vbd20d = Sup;
        for (int k = 0; k < N - 1; ++k) {
            if (vy[k] * 1e6 < 15 * 0.5 && vy[k + 1] * 1e6 > 15 * 0.5) {
                double vx1 = vx[k + 1], vx2 = vx[k];
                double vy1 = vy[k + 1], vy2 = vy[k];
                Vbd = vx2 + (vx1 - vx2) * (0.5 * 15 * 1e-6 - vy2) / (vy1 - vy2);
                Vbd20d = Vbd - (Tp - 20) * 1.1;
                break;
            }
        }
        if (Vbd20d >= 165 && Vbd20d <= 195) ++validProbe;
        ProbeVbd[i] = Vbd20d;
        ProbeVbdMin = TMath::Min(ProbeVbdMin, Vbd);
        ProbeVbdMin20d = TMath::Min(ProbeVbdMin20d, Vbd20d);
        delete g;
    }

    // ---------- 2. 第二轮：统一偏压测漏电流 ----------
    double VProbe = 0.8 * ProbeVbdMin;

    // --- 探针卡 ---
    for (int i = 1; i <= NProbe; ++i)
    {
        TGraph* g = new TGraph(Form(addIME, i), "%lg,%lg");
        int N = g->GetN();
        if (!N) { delete g; continue; }
        double* vx = g->GetX(); double* vy = g->GetY();
        for (int k = 0; k < N; ++k) { vx[k] = vx[k]; vy[k] = vy[k]; }
        double lkg = 0;
        for (int k = 0; k < N - 1; ++k) {
            if (vx[k] < VProbe && vx[k + 1] > VProbe) {
                double vx1 = vx[k + 1], vx2 = vx[k];
                double vy1 = vy[k + 1], vy2 = vy[k];
                lkg = vy2 + (vy1 - vy2) * (VProbe - vx2) / (vx1 - vx2);
                break;
            }
        }
        ProbeLKG[i] = lkg;
        ProbeLKGMin = TMath::Min(ProbeLKGMin, lkg);
        ProbeLKGMax = TMath::Max(ProbeLKGMax, lkg);
        delete g;
    }

    // ---------- 3. 绘图 ----------
    TCanvas* c00 = new TCanvas("c00", "VMap", 1000, 500);
    gPad->SetGridx(1);
    gPad->SetGridy(1);
    c00->SetRightMargin(0.17);
    TH2D* hV = new TH2D("hV", ";X;Y;V_{BD} [V]", 31, 0, 31, 15, 0, 15);
    hV->SetContour(30);
    hV->GetXaxis()->SetRange(1, 31);
    hV->GetXaxis()->SetNdivisions(-31);
    hV->GetXaxis()->SetLabelFont(42);
    hV->GetXaxis()->SetTitleOffset(1);
    hV->GetXaxis()->SetTitleFont(42);
    hV->GetXaxis()->SetLabelSize(0);
    hV->GetYaxis()->SetLabelSize(0);
    hV->GetYaxis()->SetRange(1, 15);
    hV->GetYaxis()->SetNdivisions(-15);
    hV->GetYaxis()->SetLabelFont(42);
    hV->GetYaxis()->SetTitleFont(42);
    hV->GetZaxis()->SetLabelFont(42);
    hV->GetZaxis()->SetTitleOffset(1.5);
    hV->GetZaxis()->SetTitleFont(42);
    hV->SetStats(kFALSE);
    // Row/column labels matching the standalone SQC maps: row 1 at the top,
    // ProbeCard channels CH01-CH15, Needle columns 1-15.
    for (int i = 1; i <= 15; ++i) {
        hV->GetXaxis()->SetBinLabel(i, Form("CH%02d", i));
        hV->GetXaxis()->SetBinLabel(i + 16, Form("%d", i));
        hV->GetYaxis()->SetBinLabel(i, Form("%d", 16 - i));
    }
    hV->GetXaxis()->SetLabelSize(0.02);
    hV->GetXaxis()->SetLabelFont(62);
    hV->GetYaxis()->SetLabelSize(0.02);
    hV->GetYaxis()->SetLabelFont(62);
    for (int i = 1; i <= 15; ++i) {
        for (int r = 1; r <= 15; ++r) hV->Fill(i - 0.5, r - 0.5, ProbeVbd[i]);
    }
    for (int idx = 1; idx <= 225; ++idx) {
        int col = (idx - 1) % 15 + 1;
        int row = 15 - (idx - 1) / 15;
        hV->Fill(col + 15.5 - 0.5, row - 0.5, NeedleVbd[idx]);
    }
    // Match the SQC map look: color range spans the actual Vbd data, not the
    // zero-filled gap column (which would flatten everything into one band).
    double vMin = 1e9, vMax = -1e9;
    for (int i = 1; i <= 15; ++i) {
        vMin = TMath::Min(vMin, ProbeVbd[i]);
        vMax = TMath::Max(vMax, ProbeVbd[i]);
    }
    for (int idx = 1; idx <= 225; ++idx) {
        vMin = TMath::Min(vMin, NeedleVbd[idx]);
        vMax = TMath::Max(vMax, NeedleVbd[idx]);
    }
    hV->SetMinimum(vMin);
    hV->SetMaximum(vMax);
    // SQC palette: bright low end so the black pad labels stay readable.
    double stops[] = {0., .5, 1.};
    double red[]   = {.38, .35, 1.};
    double green[] = {.62, .82, .93};
    double blue[]  = {.98, .75, .28};
    TColor::CreateGradientColorTable(3, stops, red, green, blue, 64);
    hV->Draw("COLZ");
    draw_pad_grid();
    // 1. 探针卡 15×15
    TLatex* txt = new TLatex();
    txt->SetTextSize(12);  // font 63: size in pixels
    txt->SetTextAlign(22);
    txt->SetTextFont(63);
    txt->SetTextColor(kBlack);

    for (int i = 1; i <= 15; ++i) {
        double row = 7.5;
        txt->DrawLatex(i - 0.5, row, Form("%.0f", ProbeVbd[i]));
    }

    // 2. 探针台 15×15
    for (int idx = 1; idx <= 225; ++idx) {
        int col = (idx - 1) % 15 + 1;
        int row = 15 - (idx - 1) / 15;
        txt->DrawLatex(col + 15.5, row - 0.5, Form("%.0f", NeedleVbd[idx]));
    }
    TText* ProbeCard = new TText(6.5, 15.5, "ProbeCard");
    ProbeCard->SetTextFont(23);
    ProbeCard->SetTextSize(35);
    ProbeCard->SetTextAngle(0);
    ProbeCard->Draw();
    TText* Needle = new TText(22.5, 15.5, "Needle");
    Needle->SetTextFont(23);
    Needle->SetTextSize(35);
    Needle->SetTextAngle(0);
    Needle->Draw();
    TText* Sensor = new TText(15.5, -1.3, "Sensor");
    Sensor->SetTextFont(23);
    Sensor->SetTextSize(35);
    Sensor->SetTextAngle(0);
    Sensor->SetTextAlign(22);
    Sensor->Draw();
    hV->SetTitle(" ; ; ;V_{BD} (V)");
    hV->GetZaxis()->SetLabelOffset(0.01);
    c00->SaveAs(out + "VMap_Sensor.pdf");

    TCanvas* c11 = new TCanvas("c11", "IMap", 1000, 500);
    c11->SetRightMargin(0.17);
    TH2D* hI = new TH2D("hI", ";X;Y;I_{leak} @ 0.8VbdMin [A]", 31, 0, 31, 15, 0, 15);
    hI->SetContour(30);
    hI->GetZaxis()->SetRangeUser(1e-9, 1e-7);
    hI->GetZaxis()->SetNdivisions(-3010);
    hI->GetXaxis()->SetRange(1, 31);
    hI->GetXaxis()->SetNdivisions(-31);
    hI->GetXaxis()->SetLabelFont(42);
    hI->GetXaxis()->SetTitleOffset(1);
    hI->GetXaxis()->SetTitleFont(42);
    hI->GetXaxis()->SetLabelSize(0);
    hI->GetYaxis()->SetLabelSize(0);
    hI->GetYaxis()->SetRange(1, 15);
    hI->GetYaxis()->SetNdivisions(-15);
    hI->GetYaxis()->SetLabelFont(42);
    hI->GetYaxis()->SetTitleFont(42);
    hI->GetZaxis()->SetLabelFont(42);
    hI->GetZaxis()->SetTitleOffset(1.5);
    hI->GetZaxis()->SetTitleFont(42);
    hI->SetStats(kFALSE);
    for (int i = 1; i <= 15; ++i) {
        hI->GetXaxis()->SetBinLabel(i, Form("CH%02d", i));
        hI->GetXaxis()->SetBinLabel(i + 16, Form("%d", i));
        hI->GetYaxis()->SetBinLabel(i, Form("%d", 16 - i));
    }
    hI->GetXaxis()->SetLabelSize(0.02);
    hI->GetXaxis()->SetLabelFont(62);
    hI->GetYaxis()->SetLabelSize(0.02);
    hI->GetYaxis()->SetLabelFont(62);
    for (int i = 1; i <= 15; ++i) {
        for (int r = 1; r <= 15; ++r) hI->Fill(i - 0.5, r - 0.5, ProbeLKG[i] / 15);
    }
    for (int idx = 1; idx <= 225; ++idx) {
        int col = (idx - 1) % 15 + 1;
        int row = 15 - (idx - 1) / 15;
        hI->Fill(col + 15.5 - 0.5, row - 0.5, NeedleLKG[idx]);
    }

    c11->cd(1);
    gPad->SetGridx(1);
    gPad->SetGridy(1);
    gPad->SetLogz();
    hI->Draw("COLZ");
    draw_pad_grid();
    // 1. 探针卡 15×15
    txt->SetTextSize(13);  // font 63: size in pixels
    txt->SetTextAlign(22);

    for (int i = 1; i <= 15; ++i) {
        double row = 7.5;
        txt->DrawLatex(i - 0.5, row, Form("%.0f", ProbeLKG[i] / 15 * 1e9));
    }

    // 2. 探针台 15×15
    for (int idx = 1; idx <= 225; ++idx) {
        int col = (idx - 1) % 15 + 1;
        int row = 15 - (idx - 1) / 15;
        txt->DrawLatex(col + 15.5, row - 0.5, Form("%.0f", NeedleLKG[idx] * 1e9));
    }
    // 放在 hV->Draw("COLZ"); 或 hI->Draw("COLZ"); 之后
    TLatex* note = new TLatex();
    note->SetNDC();
    note->SetTextSize(0.03);
    note->SetTextFont(42);
    note->DrawLatex(0.05, 0.96, "Values * 1e9 on the grid");
    ProbeCard->SetTextFont(23);
    ProbeCard->SetTextSize(35);
    ProbeCard->Draw();

    Needle->SetTextFont(23);
    Needle->SetTextSize(35);
    Needle->Draw();

    Sensor->SetTextFont(23);
    Sensor->SetTextSize(35);
    Sensor->SetTextAlign(22);
    Sensor->Draw();

    hI->SetTitle(" ; ; ;Leakage Current (A)");
    hI->GetZaxis()->SetLabelOffset(0.01);

    c11->SaveAs(out + "IMap_Sensor.pdf");
    // 直方图
    TCanvas* c4 = new TCanvas("c4", "IV Curve", 2000, 1000);
    c4->Divide(2, 1);
    gPad->SetRightMargin(0.15);

    // --- ProbeCard IV (正数，保持不变) ---
    c4->cd(1);
    gPad->SetLogy(1);
    gPad->DrawFrame(0., 1e-10, 260, 5e-5);
    for (int i = 1; i < 16; i++) {
        TGraph* g11 = new TGraph(Form(addIME, i), "%lg,%lg");
        g11->Draw("same");
        g11->SetLineColor(3 + i);
        g11->SetTitle(" ; ;Bias (V) ;Leakage Current (A)");
    }
    TText* IMEI = new TText(100, 5.3E-5, "ProbeCard");
    IMEI->SetTextFont(23);
    IMEI->SetTextSize(35);
    IMEI->SetTextAngle(0);
    IMEI->Draw();

    // --- Needle IV (负数，取绝对值) ✅ 修改 ---
    c4->cd(2);
    gPad->SetLogy(1);
    gPad->DrawFrame(0., 1e-11, 260, 5e-5);
    for (int j = 1; j <= 225; ++j) {
        if (j % 15 == 0 || (j - 1) % 15 == 0) continue;
        if (j <= 15 || j >= 210) continue;
        TGraph* g1 = &needle.curves[j];
        g1->Draw("same L");
        g1->SetLineColor((j - 1) % 15 + 2);
        g1->SetTitle(" ;Bias (V) ;Leakage Current (A)");
    }
    TText* IHEPI = new TText(100, 5.3E-5, "Needle");
    IHEPI->SetTextFont(23);
    IHEPI->SetTextSize(35);
    IHEPI->SetTextAngle(0);
    IHEPI->Draw();

    c4->SaveAs(out + "IVCurve_Sensor.pdf");

    // ---------- 3.5 CQC 通道 vs SQC 逐 pad IV 对比：每通道一个 PDF，左 1 条 CQC(÷15)，右内部 13 条 SQC pad ----------
    // 通道 ch 对应第 ch 列 (idx-1)%15+1 == ch，与 SQC 列平均约定一致
    // 暂时排除外圈 pad（行 1/15）：每列只画内部行 2-14；第 1/15 列整列属外圈，右图画提示文字
    // 注意：TPDF 对 90° 旋转文字渲染有字距 bug（字符重叠），因此这里全部使用横排文字，
    // 风格与 IVCurve_Sensor.pdf 一致（无网格、无竖排 y 轴标题、单位横排在左上角）
    for (int ch = 1; ch <= 15; ++ch) {
        TCanvas* c5 = new TCanvas(Form("c5_%d", ch), Form("IV CQC vs SQC CH%d", ch), 1200, 600);
        c5->Divide(2, 1);
        TLatex* lab5 = new TLatex();
        lab5->SetNDC();
        lab5->SetTextFont(42);

        // --- 左：CQC 通道电流 ÷15 折算成每 pad 等效 ---
        c5->cd(1);
        gPad->SetLogy(1);
        TH1F* hf5 = gPad->DrawFrame(0., 1e-11, 220., 1e-5);
        hf5->GetXaxis()->SetTitle("Bias (V)");
        TGraph* gCqc = new TGraph(Form(addIME, ch), "%lg,%lg");
        int Nc = gCqc->GetN();
        if (Nc) {
            double* vx = gCqc->GetX(); double* vy = gCqc->GetY();
            for (int k = 0; k < Nc; ++k) { vx[k] = std::abs(vx[k]); vy[k] = std::abs(vy[k]) / 15.; }
            gCqc->SetLineColor(kRed);
            gCqc->SetLineWidth(2);
            gCqc->Draw("same L");
        }
        lab5->SetTextSize(0.05);
        lab5->SetTextAlign(22);
        lab5->DrawLatex(0.50, 0.93, Form("CQC CH%d / 15", ch));
        lab5->SetTextSize(0.032);
        lab5->SetTextAlign(11);
        lab5->DrawLatex(0.03, 0.93, "I (A)");

        // --- 右：SQC 第 ch 列的内部 13 个 pad（行 2-14；外圈行 1/15 暂时排除）+ 内部列平均（黑虚线）---
        c5->cd(2);
        gPad->SetLogy(1);
        TH1F* hf5b = gPad->DrawFrame(0., 1e-11, 220., 1e-5);
        hf5b->GetXaxis()->SetTitle("Bias (V)");
        TGraph* padg[15] = { 0 };
        int Nmax = 0;
        int nPad = 0;
        // 13 种高对比度颜色（显式 RGB，白底清晰可见；ROOT 内建色 8-15 及 +1/+2 变体偏浅不可用）
        int col13[13];
        int rgb13[13][3] = {
            {215, 48, 39},   {43, 131, 186},  {35, 139, 69},   {197, 27, 125},
            {0, 150, 200},   {252, 140, 20},  {127, 180, 0},   {0, 140, 120},
            {60, 90, 200},   {230, 80, 140},  {140, 60, 200},  {160, 100, 0},
            {80, 160, 60}
        };
        for (int i = 0; i < 13; ++i) col13[i] = TColor::GetColor(rgb13[i][0], rgb13[i][1], rgb13[i][2]);
        if (ch >= 2 && ch <= 14) {   // 第 1/15 列整列属外圈，无内部 pad
            for (int r = 1; r <= 13; ++r) {   // r=1..13 对应行 14..2；r=0/14 是外圈行 15/1
                int idx = ch + 15 * r;
                TGraph* gp = &needle.curves[idx];
                int N = gp->GetN();
                if (N > Nmax) Nmax = N;
                gp->SetLineColor(col13[r - 1]);
                gp->SetLineWidth(1);
                gp->Draw("same L");
                padg[r] = gp;
                ++nPad;
            }
        }
        lab5->SetTextSize(0.05);
        lab5->SetTextAlign(22);
        lab5->DrawLatex(0.50, 0.93, Form("SQC inner pads, col %d", ch));
        lab5->SetTextSize(0.032);
        lab5->SetTextAlign(11);
        lab5->DrawLatex(0.03, 0.93, "I (A)");
        if (nPad > 0) {
            TGraph* gMean = nullptr;
            if (Nmax > 0) {
                double* sx = new double[Nmax];
                double* sy = new double[Nmax];
                int* cn = new int[Nmax];
                for (int k = 0; k < Nmax; ++k) { sx[k] = 0; sy[k] = 0; cn[k] = 0; }
                for (int r = 1; r <= 13; ++r) {
                    if (!padg[r]) continue;
                    int N = padg[r]->GetN();
                    for (int k = 0; k < N && k < Nmax; ++k) {
                        double x, y; padg[r]->GetPoint(k, x, y);
                        sx[k] = x; sy[k] += y; ++cn[k];
                    }
                }
                gMean = new TGraph(Nmax);
                int m = 0;
                for (int k = 0; k < Nmax; ++k) if (cn[k]) gMean->SetPoint(m++, sx[k], sy[k] / cn[k]);
                delete[] sx; delete[] sy; delete[] cn;
                gMean->SetLineColor(kBlack);
                gMean->SetLineStyle(2);
                gMean->SetLineWidth(1);
                gMean->Draw("same L");
            }
            // 图例放右下角空白区（低电流、高偏压），3 列紧凑白底，底边避开 x 轴刻度/标题
            TLegend* lg2 = new TLegend(0.60, 0.11, 0.98, 0.40);
            lg2->SetNColumns(3);
            lg2->SetBorderSize(1);
            lg2->SetTextSize(0.028);
            lg2->SetTextFont(42);
            for (int r = 1; r <= 13; ++r) if (padg[r]) lg2->AddEntry(padg[r], Form("r%d", 15 - r), "l");
            if (gMean) lg2->AddEntry(gMean, "mean", "l");
            lg2->Draw();
        } else {
            // 第 1/15 列整列都是外圈，无内部 pad
            lab5->SetTextSize(0.04);
            lab5->SetTextAlign(22);
            lab5->DrawLatex(0.50, 0.45, "outer-ring column:");
            lab5->DrawLatex(0.50, 0.37, "all pads excluded");
        }

        c5->SaveAs(Form("%sIVCQCvsSQC_CH%02d_Sensor.pdf", out.Data(), ch));
    }
    std::cout << "15 per-channel IV PDFs saved: IVCQCvsSQC_CH01..15_Sensor.pdf" << std::endl;

    // ---------- 4. 打印汇总 ----------
    std::cout << "ProbeCard  Vbd min = " << ProbeVbdMin20d << std::endl;
    std::cout << "Needle     Vbd min = " << needle.minimum << std::endl;
    std::cout << "Valid  ProbeCard = " << validProbe << "/" << NProbe << std::endl;
    std::cout << "Valid  Needle    = " << needle.valid << "/" << NNeedle << std::endl;

    // ---------- 5. 计算并保存 Vbd 统计量 ----------
    TH1F* hProbe = new TH1F("hProbe", "ProbeCard Vbd;Vbd [V];Counts", 100, 0, Sup);
    for (int i = 1; i <= 15; ++i) hProbe->Fill(ProbeVbd[i]);
    double meanProbe = hProbe->GetMean();
    double rmsProbe = hProbe->GetRMS();
    double ProbeIRatio = ProbeLKGMax / ProbeLKGMin;
    std::ofstream csv(out + "crosscheck.csv");
    csv << sqc::summaryHeader;

    // --- 探针卡 15 通道 ---
    csv << "ProbeCard,"
        << std::fixed << std::setprecision(2) << meanProbe << ","
        << std::fixed << std::setprecision(2) << rmsProbe << ","
        << std::fixed << std::setprecision(2) << ProbeVbdMin20d << ","
        << std::fixed << std::setprecision(2) << (rmsProbe / meanProbe * 100) << "%,"
        << std::fixed << std::setprecision(2) << ProbeIRatio << ","
        << std::scientific << std::setprecision(2) << ProbeLKGMin << ","
        << std::scientific << std::setprecision(2) << ProbeLKGMax << ","
        << validProbe << "\n";

    sqc::writeSummary(csv, needle);
    csv.close();
    std::cout << "CSV saved: crosscheck.csv" << std::endl;

    TString outputDir = out;
    while (outputDir.EndsWith("/")) outputDir.Remove(outputDir.Length() - 1);
    TString sensorName = gSystem->BaseName(addIHEP.Data());
    sensorName.ReplaceAll("-%d.csv", "");
    const TString rootFilePath = outputDir + "/" + sensorName + ".root";
    TFile rootFile(rootFilePath, "RECREATE");
    if (rootFile.IsZombie()) {
        std::cerr << "Could not create ROOT output file: " << rootFilePath << std::endl;
        return;
    }

    rootFile.cd();
    sqc::writeTree(needle);

    int channelID = 0;
    double channelVbd20C_V = 0.0;
    double channelLeakageCurrent_A = 0.0;
    TTree cqcChannelResults("CQC_results", "Matched CQC per-channel Vbd and leakage current");
    cqcChannelResults.Branch("channel_id", &channelID, "channel_id/I");
    cqcChannelResults.Branch("vbd_corrected_20C_V", &channelVbd20C_V,
                             "vbd_corrected_20C_V/D");
    cqcChannelResults.Branch("leakage_current_A", &channelLeakageCurrent_A,
                             "leakage_current_A/D");
    for (int channel = 1; channel <= NProbe; ++channel) {
        if (!ProbeVbdValid[channel]) continue;
        channelID = channel;
        channelVbd20C_V = ProbeVbd[channel];
        channelLeakageCurrent_A = ProbeLKG[channel];
        cqcChannelResults.Fill();
    }
    cqcChannelResults.Write();
    rootFile.Close();
    std::cout << "ROOT file saved: " << rootFilePath << std::endl;
}
