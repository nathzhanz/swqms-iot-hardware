% =====================================================================
%  SWQMS ML v3  -  ThingSpeak MATLAB Analysis  (Kelompok 3 UNJ)
%  Alur: kanal DATA (ESP32) -> skrip ini (ML) -> kanal ANALISIS + bot Discord
%  Dijalankan tiap 1 menit lewat TimeControl.
%  ML1 : MLR  -> persen air tercemar -> sisa menit ke 90% / 99% (fisika k = Q/V)
%  ML2 : Decision Tree -> jenis kondisi air (kelas 0..5)
%  Notifikasi 3 level: 1 HATI-HATI (10%), 2 WASPADA (50%), 3 BAHAYA (90%)
% =====================================================================

%% 1. PENGATURAN  (isi bagian ini saja)
chData  = 3509969;                       % kanal data (dari ESP32)
rkData  = '';                            % Read API Key kanal data, isi bila kanal PRIVATE
chAn    = 3603806;                       % kanal analisis (hasil ML)
wkAn    = 'ISI_WRITE_KEY_KANAL_ANALISIS';   % Write API Key kanal analisis
rkAn    = '';                            % Read API Key kanal analisis, isi bila PRIVATE
discordURL    = 'ISI_WEBHOOK_DISCORD';   % URL webhook Discord
KIRIM_DISCORD = true;                    % false = uji coba tanpa kirim ke Discord
PH_OFFSET     = 0.6;                     % koreksi sementara pH (sensor belum dikalibrasi). Setelah kalibrasi -> 0

%% 2. KONSTANTA MODEL (hasil training swqms_ml3.py - jangan diubah manual)
N = 10;  V = 20.0;  ALPHA = 0.1;  PERSIST = 2;  CALM_RESET = 5;
P = [0.1 0.5 0.9];
B0 = -15.8972352;
B  = [4.0168353 -1.9290739 2.3484651 -0.0112754 -0.2853186 -0.1058595 0.1415762 -0.3292795 0.0856896 0.1295938];
T0 = 29891520;  WRAP = 10000;            % penanda waktu data terakhir (menit)

%% 3. BACA STATE terakhir dari kanal analisis
lvPrev = 0;  kelasPrev = NaN;  base = NaN;  pack = 0;  tLast = NaN;
try
    if isempty(rkAn)
        st = thingSpeakRead(chAn, 'Fields', 1:8, 'NumPoints', 1);
    else
        st = thingSpeakRead(chAn, 'Fields', 1:8, 'NumPoints', 1, 'ReadKey', rkAn);
    end
catch
    st = [];
end
if ~isempty(st) && numel(st) >= 8
    if ~isnan(st(3)), lvPrev = st(3); end
    if ~isnan(st(4)), kelasPrev = st(4); end
    if ~isnan(st(5)), base   = st(5); end
    if ~isnan(st(6)), pack   = st(6); end
    if ~isnan(st(7)), tLast  = st(7); end
end

%% 4. BACA data mentah 15 menit terakhir (TDS, pH, suhu, debit)
lanjut = true;
try
    if isempty(rkData)
        [d, ts] = thingSpeakRead(chData, 'Fields', [1 2 3 4], 'NumMinutes', 15);
    else
        [d, ts] = thingSpeakRead(chData, 'Fields', [1 2 3 4], 'NumMinutes', 15, 'ReadKey', rkData);
    end
catch
    d = [];
end
if isempty(d)
    lanjut = false;  disp('Tidak ada data 15 menit terakhir (alat mati / belum kirim).');
end
if lanjut
    ok = all(~isnan(d), 2) & (d(:,1) > 5);        % buang baris rusak (TDS 0 / NaN)  d = d(ok, :);  ts = ts(ok);
    if size(d, 1) < 6
        lanjut = false;  disp('Data belum cukup (butuh >= 6 titik).');
    end
end
if lanjut
    tm = minutes(ts - ts(end));                                  % menit relatif data terakhir (<= 0)
    [tm, iu] = unique(tm);  d = d(iu, :);
    tRel = mod(round((posixtime(ts(end))/60 - T0)*10)/10, WRAP);
    if ~isnan(tLast) && mod(tRel - tLast, WRAP) < 0.75
        lanjut = false;  disp('Belum ada data baru sejak proses terakhir.');
    end
end
g = -(N-1):0;
if lanjut && tm(1) > g(1) + 0.5
    lanjut = false;  disp('Data belum menutupi jendela 10 menit.');
end

%% 5. HITUNG
if lanjut
    % --- 5a. jendela 10 titik, 1 titik per menit (interpolasi) ---
    y  = interp1(tm, d(:,1), g, 'linear');
    yp = interp1(tm, d(:,2), g, 'linear');
    ys = interp1(tm, d(:,3), g, 'linear');
    yq = interp1(tm, d(:,4), g, 'linear');
    x = 0:N-1;  H = N/2;
    p1 = polyfit(x, y, 1);                slope = p1(1);                 % ppm/menit
    pa = polyfit(x(1:H), y(1:H), 1);      pb = polyfit(x(H+1:N), y(H+1:N), 1);
    curv = pb(1) - pa(1);
    res  = y - (p1(2) + p1(1)*x);         rstd = sqrt(mean(res.^2));
    jmax = max(abs(diff(y)));
    pp = polyfit(x, yp, 1);               ph_slope = pp(1);
    tds = y(N);  ph = yp(N) + PH_OFFSET;  suhu = ys(N);  debit = mean(yq);

    % --- 5b. ML2: decision tree -> jenis kondisi ---
    if ph <= 8.48542
        if ph <= 6.52107
            if ph <= 6.48729
                if ph <= 6.44840
                    kelas = 2;
                else
                    kelas = 2;
                end
            else
                kelas = 2;
            end
        else
            if slope <= 1.70725
                if tds <= 325.35471
                    if rstd <= 13.66127
                        if rstd <= 0.11299
                            kelas = 0;      % air tenang & datar -> NORMAL (disesuaikan data asli)
                        else
                            kelas = 0;
                        end
                    else
                        if suhu <= 24.91732
                            kelas = 5;
                        else
                            kelas = 5;
                        end
                    end
                else
                    if rstd <= 0.20239
                        kelas = 4;          % TDS tinggi tapi stabil (disesuaikan data asli)
                    else
                        if jmax <= 61.69864
                            kelas = 4;
                        else
                            kelas = 5;
                        end
                    end
                end
            else
                if jmax <= 109.33228
                    if tds <= 201.22639
                        if jmax <= 57.84704
                            kelas = 1;
                        else
                            kelas = 5;
                        end
                    else
                        if tds <= 313.49480
                            kelas = 1;
                        else
                            kelas = 1;
                        end
                    end
                else
                    if slope <= 51.20144
                        if tds <= 420.94722
                            kelas = 5;
                        else
                            kelas = 5;
                        end
                    else
                        if rstd <= 67.52420
                            kelas = 1;
                        else
                            kelas = 1;
                        end
                    end
                end
            end
        end
    else
        if ph <= 8.51881
            kelas = 3;
        else
            if ph <= 8.55175
                kelas = 3;
            else
                if ph <= 8.58422
                    kelas = 3;
                else
                    kelas = 3;
                end
            end
        end
    end

    % --- 5c. baseline TDS normal (rata-rata bergerak, hanya saat NORMAL) ---
    if isnan(base), base = tds; end
    if kelas == 0, base = base + ALPHA*(tds - base); end

    % --- 5d. ML1: MLR -> persen tercemar f ---
    delta = max(tds - base, 1);  sl = max(slope, 0.01);  q = max(debit, 1);
    a = log(delta);  b = log(sl);  c = log(q);
    xf = [a b c curv a*a b*b a*b c*c a*c b*c];
    z  = B0 + sum(B .* xf);
    fh = 1/(1 + exp(-z));
    aktif = (kelas == 1) && (slope > 0.05) && ((tds - base) > 0);

    % --- 5e. mesin notifikasi (state dibaca dari kanal analisis) ---
    BS = PERSIST + 1;
    calm = floor(pack / BS^3);  r = pack - calm*BS^3;
    cnt = [mod(r, BS), mod(floor(r/BS), BS), floor(r/BS^2)];
    lv = lvPrev;
    if aktif
        for j = 1:3
            if fh >= P(j), cnt(j) = min(cnt(j) + 1, PERSIST); else cnt(j) = 0; end
        end
        for j = 3:-1:1
            if cnt(j) >= PERSIST, lv = max(lv, j); break; end
        end
    end
    if kelas == 0
        calm = min(calm + 1, CALM_RESET);
        if calm >= CALM_RESET, lv = 0;  cnt = [0 0 0]; end
    else
        calm = 0;
    end

    % --- 5f. perkiraan waktu (fisika tangki: f(t) = 1 - exp(-k t), k = Q/V) ---
    persen = NaN;  sisa90 = NaN;  sisa99 = NaN;
    if aktif
        k  = q/1000/V;  om = max(1 - fh, 1e-3);
        persen = fh*100;
        sisa90 = min(max(log(om/(1 - P(3)))/k/60, 0), 180);
        sisa99 = min(max(log(om/0.01)/k/60, 0), 600);
    end
    st8 = 1;
    if kelas == 0, st8 = 0; elseif kelas == 2 || kelas == 3, st8 = 2; end
    if lv >= 3, st8 = 2; elseif lv >= 1 && st8 < 1, st8 = 1; end

    %% 6. NOTIFIKASI DISCORD (kirim sekali setiap level naik / saat kembali normal)
    lvState = lv;  msg = '';
    if lv > lvPrev
        info = sprintf('TDS %.0f ppm (normal %.0f ppm) | debit %.1f mL/s | perkiraan tercemar %.0f%% | ~%.0f menit lagi mencapai 90%%, ~%.0f menit lagi hampir 100%% (99%%)', ...
                       tds, base, debit, persen, sisa90, sisa99);
        if lv == 1
            msg = [':yellow_circle: **HATI-HATI** - ada air masuk ke sumber (sekitar 10% tercemar).' newline info];
        elseif lv == 2
            msg = [':orange_circle: **WASPADA** - sekitar 50% air sudah tercemar.' newline info];
        else
            msg = [':red_circle: **BAHAYA** - sekitar 90% air tercemar! **SEGERA CARI CELAH AIR YANG MENCEMARI DAN SEGERA TUTUP!**' newline info];
        end
    elseif lv == 0 && lvPrev > 0
        msg = ':green_circle: **NORMAL** - TDS kembali ke kisaran normal, notifikasi di-reset.';
    end
    if isempty(msg) && ~isnan(kelasPrev) && kelas ~= kelasPrev
        namaK = {'NORMAL','INTRUSI TDS','PH ASAM','PH BASA','TDS TINGGI STABIL','SENSOR ANOMALI'};
        msg = sprintf(':information_source: Kondisi air berubah: **%s** | TDS %.0f ppm, pH %.2f, suhu %.1f C, debit %.1f mL/s', ...
                      namaK{kelas+1}, tds, ph, suhu, debit);
    end
    if ~isempty(msg) && KIRIM_DISCORD
        try
            opt = weboptions('MediaType', 'application/json', 'RequestMethod', 'post', 'Timeout', 10);
            webwrite(discordURL, struct('content', msg), opt);
            disp(['Discord terkirim: level ' num2str(lv)]);
        catch err
            lvState = lvPrev;                                  % gagal kirim -> coba lagi menit depan
            disp(['Discord GAGAL: ' err.message]);
        end
    elseif ~isempty(msg)
        disp(['[UJI, tidak dikirim] ' msg]);
    end

    %% 7. TULIS hasil + state ke kanal analisis (field 1..8)
    packBaru = cnt(1) + BS*cnt(2) + BS^2*cnt(3) + BS^3*calm;
    try
        thingSpeakWrite(chAn, [persen sisa90 lvState kelas base packBaru tRel st8], 'WriteKey', wkAn);
        fprintf('kelas=%d level=%d persen=%.1f sisa90=%.1f menit base=%.1f\n', kelas, lvState, persen, sisa90, base);
    catch err
        disp(['Tulis ditunda: ' err.message]);   % mis. "Requests are too frequent": jangan klik Run manual saat React aktif
    end
end
