import type { DocType } from '@/types/api';

export interface MockDocumentLine {
  y: number;
  text: string;
  bold?: boolean;
  muted?: boolean;
  size?: number;
}

export interface MockDocumentSheet {
  heading: string;
  subHeading: string;
  lines: MockDocumentLine[];
}

/**
 * Lightweight vector document mock pages rendered inside 0..1000 SVG viewBox.
 * Guarantees crisp offline previews and mathematically exact bounding-box alignment
 * without copying multi-megabyte embedded base64 images from Stitch HTML files.
 */
export function getMockDocumentSheet(docType: DocType, pageNumber: number): MockDocumentSheet {
  if (docType === 'supplier_quote') {
    return {
      heading: 'SRI LAKSHMI PACKAGING INDUSTRIES',
      subHeading: 'Quotation #SLP-2026-418  ·  Corrugated Bakery Boxes',
      lines: [
        { y: 200, text: 'Qty: 1,200 Food-Grade Kraft Boxes @ Rs. 35/unit', size: 28 },
        { y: 270, text: 'Packaging & Printing Setup: Included in unit rate', muted: true, size: 24 },
        { y: 345, text: 'Delivery Lead Time: 10 working days ex-factory', muted: true, size: 24 },
        { y: 495, text: 'Payment Terms: Net 90 days from invoice date.', bold: true, size: 28 },
        { y: 550, text: 'Late balance interest at 24% p.a. compounded.', size: 25 },
        { y: 695, text: 'Total Estimated Value: Rs. 42,000/-', bold: true, size: 28 },
        { y: 745, text: '(Taxes as applicable at dispatch — GST not itemized)', muted: true, size: 24 },
        { y: 865, text: 'Authorised Signatory — Subject to Bangalore jurisdiction', muted: true, size: 22 },
      ],
    };
  }

  if (pageNumber === 2) {
    return {
      heading: 'COMMERCIAL RENTAL AGREEMENT — PAGE 2',
      subHeading: 'Shop No. 14, 4th Block, Jayanagar, Bengaluru',
      lines: [
        { y: 265, text: '3. Monthly Rent: Rs. 25,000/-  [revised from 22,000]', bold: true, size: 28 },
        { y: 325, text: 'Annual escalation: 15% upon renewal every 11 months.', size: 25 },
        { y: 455, text: '4. Maintenance / CAM: Rs. 3,500/- payable monthly.', size: 25 },
        { y: 540, text: '5. Electricity & Water: As charged by Lessor.', muted: true, size: 24 },
        { y: 650, text: '8. Lock-in Period: 6 months from commencement.', muted: true, size: 24 },
        { y: 760, text: '9. Sub-letting: Strictly prohibited without consent.', muted: true, size: 24 },
        { y: 870, text: 'Lessor Signature  ______________   Lessee Signature  ______________', muted: true, size: 22 },
      ],
    };
  }

  return {
    heading: 'COMMERCIAL RENTAL AGREEMENT — PAGE 1',
    subHeading: '11-Month Shop Lease  ·  Stamp Paper Reference #KA-2026-991',
    lines: [
      { y: 200, text: 'Between Lessor (Owner) and Lessee (Tenant / Shop Unit).', muted: true, size: 24 },
      { y: 345, text: '6. Security Deposit: Rs. 2,50,000/- interest-free,', bold: true, size: 28 },
      { y: 405, text: 'adjusted against damages at Lessor’s sole discretion.', size: 26 },
      { y: 615, text: 'Deposit refund timeline: [No deadline specified in clause]', bold: true, size: 26 },
      { y: 675, text: 'Returned upon vacating and handover of shop keys.', muted: true, size: 24 },
      { y: 815, text: '7. Notice Period: 60 days prior written notice.', muted: true, size: 24 },
      { y: 885, text: 'Witness 1: ________________   Witness 2: ________________', muted: true, size: 22 },
    ],
  };
}
