/**
 * Google Apps Script Web App for Legacy App Lead Hunter (2-way sync).
 *
 * Setup (once, 60 seconds):
 * 1. Open your Google Sheet -> Extensions -> Apps Script.
 * 2. Replace Code.gs with this file and click Save.
 * 3. Click Deploy -> New deployment -> Type: Web app.
 *    - Execute as: Me
 *    - Who has access: Anyone
 * 4. Copy the Web app URL into your local .env as GOOGLE_SHEET_WEBHOOK_URL.
 */

function doPost(e) {
  try {
    var payload = JSON.parse(e.postData.contents);
    var ss = SpreadsheetApp.getActiveSpreadsheet();
    var sheet = payload.gid ? getSheetByGid_(ss, Number(payload.gid)) : ss.getActiveSheet();
    if (!sheet) {
      return jsonResponse_({ ok: false, error: "Sheet tab not found" });
    }

    var headers = sheet.getRange(1, 1, 1, sheet.getLastColumn()).getValues()[0];

    if (payload.action === "update_status") {
      var rowNum = Number(payload.row_number);
      if (!rowNum || rowNum < 2) {
        return jsonResponse_({ ok: false, error: "Invalid row_number" });
      }
      if (payload.status !== undefined) {
        setCellByHeader_(sheet, headers, rowNum, "Status", payload.status);
      }
      if (payload.email_subject !== undefined) {
        setCellByHeader_(sheet, headers, rowNum, "Email_Subject", payload.email_subject);
      }
      if (payload.email_body !== undefined) {
        setCellByHeader_(sheet, headers, rowNum, "Email_Body", payload.email_body);
      }
      if (payload.reviewed_by !== undefined) {
        setCellByHeader_(sheet, headers, rowNum, "Reviewed_By", payload.reviewed_by);
      }
      if (payload.sent_by !== undefined) {
        setCellByHeader_(sheet, headers, rowNum, "Sent_By", payload.sent_by);
      }
      if (payload.sent_at !== undefined) {
        setCellByHeader_(sheet, headers, rowNum, "Sent_At", payload.sent_at);
      }
      return jsonResponse_({ ok: true, updated_row: rowNum });
    }

    if (payload.action === "append_leads") {
      var rows = payload.rows || [];
      var existing = getExistingKeys_(sheet, headers);
      var appended = 0;
      var skipped = 0;

      rows.forEach(function (rowObj) {
        var urlKey = String(rowObj.Play_Store_URL || "").trim().toLowerCase();
        var emailKey = String(rowObj.Contact_Email || "").trim().toLowerCase();
        if ((urlKey && existing.urls[urlKey]) || (emailKey && emailKey !== "not found" && existing.emails[emailKey])) {
          skipped += 1;
          return;
        }
        var line = headers.map(function (h) {
          return rowObj[h] !== undefined ? rowObj[h] : "";
        });
        sheet.appendRow(line);
        if (urlKey) existing.urls[urlKey] = true;
        if (emailKey && emailKey !== "not found") existing.emails[emailKey] = true;
        appended += 1;
      });

      return jsonResponse_({ ok: true, appended: appended, skipped_duplicates: skipped });
    }

    return jsonResponse_({ ok: false, error: "Unknown action" });
  } catch (err) {
    return jsonResponse_({ ok: false, error: String(err) });
  }
}

function getSheetByGid_(ss, gid) {
  var sheets = ss.getSheets();
  for (var i = 0; i < sheets.length; i++) {
    if (sheets[i].getSheetId() === gid) return sheets[i];
  }
  return null;
}

function setCellByHeader_(sheet, headers, rowNum, headerName, value) {
  var colIdx = headers.indexOf(headerName);
  if (colIdx !== -1 && value !== undefined) {
    sheet.getRange(rowNum, colIdx + 1).setValue(value);
  }
}

function getExistingKeys_(sheet, headers) {
  var urls = {};
  var emails = {};
  var lastRow = sheet.getLastRow();
  if (lastRow < 2) return { urls: urls, emails: emails };

  var urlCol = headers.indexOf("Play_Store_URL");
  var emailCol = headers.indexOf("Contact_Email");
  var data = sheet.getRange(2, 1, lastRow - 1, headers.length).getValues();

  data.forEach(function (r) {
    if (urlCol !== -1 && r[urlCol]) urls[String(r[urlCol]).trim().toLowerCase()] = true;
    if (emailCol !== -1 && r[emailCol]) emails[String(r[emailCol]).trim().toLowerCase()] = true;
  });
  return { urls: urls, emails: emails };
}

function jsonResponse_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}
